"""Sićušni lažni Parakeet TDT u ONNX formatu (istupakov/onnx-asr raspored datoteka) za test fp32 puta (M7.5b4).

Pravi fp32 model ima ~2,6 GB i lokalno se ne može skinuti (HuggingFace), pa test kroz pravi onnx-asr vrti
ovaj: koder uzme svaku 8. značajku (kao poduzorkovanje 8×), dekoder+joiner je jedno množenje matricom.
Tokeni su zato proizvoljni, ali put je stvaran: onnx-asr čita config/vocab, računa značajke, dekodira TDT
s koracima — a test provjeri da OnnxAsrRec zapiše trajanje svakog tokena.

Treba paket `onnx` (samo za testove; bez njega se test preskače).
"""
from pathlib import Path

import numpy as np

D = 128          # dimenzija izlaza kodera = broj značajki (nemo128)
H = 4            # stanje dekodera (prolazi kroz nepromijenjeno)
TRAJANJA = 5     # TDT trajanja 0..4
VOCAB = ["<unk>", "▁do", "bar", "▁dan", "11", "▁je", ",", "<blk>"]


def napravi(mapa, seed=7):
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    mapa = Path(mapa)
    mapa.mkdir(parents=True, exist_ok=True)
    (mapa / "vocab.txt").write_text("".join(f"{t} {i}\n" for i, t in enumerate(VOCAB)), encoding="utf-8")
    (mapa / "config.json").write_text('{"model_type": "nemo-conformer-tdt", "features_size": 128, '
                                      '"subsampling_factor": 8, "max_tokens_per_step": 10}', encoding="utf-8")
    opset = [helper.make_opsetid("", 17)]

    # koder: audio_signal [B, 128, T] → outputs [B, 128, ceil(T/8)], encoded_lengths = (length - 1) // 8 + 1
    c = {n: numpy_helper.from_array(np.array(v, np.int64), n) for n, v in
         {"z": [0], "kraj": [1 << 40], "os": [2], "korak": [8], "jedan": [1], "osam": [8]}.items()}
    g = helper.make_graph(
        [helper.make_node("Slice", ["audio_signal", "z", "kraj", "os", "korak"], ["outputs"]),
         helper.make_node("Sub", ["length", "jedan"], ["l1"]),
         helper.make_node("Div", ["l1", "osam"], ["l2"]),
         helper.make_node("Add", ["l2", "jedan"], ["encoded_lengths"])],
        "koder",
        [helper.make_tensor_value_info("audio_signal", TensorProto.FLOAT, ["B", D, "T"]),
         helper.make_tensor_value_info("length", TensorProto.INT64, ["B"])],
        [helper.make_tensor_value_info("outputs", TensorProto.FLOAT, ["B", D, "U"]),
         helper.make_tensor_value_info("encoded_lengths", TensorProto.INT64, ["B"])],
        initializer=list(c.values()))
    onnx.save(helper.make_model(g, opset_imports=opset, ir_version=8), str(mapa / "encoder-model.onnx"))

    # dekoder+joiner: encoder_outputs [1, 128, 1] → outputs [1, 1, 1, V + 5] = x · W (+ jak blank kad je tiho)
    rng = np.random.default_rng(seed)
    w = rng.normal(0, 1, (D, len(VOCAB) + TRAJANJA)).astype(np.float32)
    b = np.zeros(len(VOCAB) + TRAJANJA, np.float32)
    b[len(VOCAB) - 1] = 2.0                       # blank kad nema ničeg jakog
    b[len(VOCAB) + 1] = 1.0                       # najčešće trajanje 1
    nodes = [helper.make_node("Reshape", ["encoder_outputs", "oblik"], ["x"]),
             helper.make_node("MatMul", ["x", "W"], ["y"]),
             helper.make_node("Add", ["y", "b"], ["y2"]),
             helper.make_node("Reshape", ["y2", "oblik_izlaza"], ["outputs"]),
             helper.make_node("Identity", ["input_states_1"], ["output_states_1"]),
             helper.make_node("Identity", ["input_states_2"], ["output_states_2"])]
    init = [numpy_helper.from_array(np.array([1, D], np.int64), "oblik"),
            numpy_helper.from_array(np.array([1, 1, 1, len(VOCAB) + TRAJANJA], np.int64), "oblik_izlaza"),
            numpy_helper.from_array(w, "W"), numpy_helper.from_array(b, "b")]
    g = helper.make_graph(
        nodes, "dekoder",
        [helper.make_tensor_value_info("encoder_outputs", TensorProto.FLOAT, [1, D, 1]),
         helper.make_tensor_value_info("targets", TensorProto.INT32, [1, 1]),
         helper.make_tensor_value_info("target_length", TensorProto.INT32, [1]),
         helper.make_tensor_value_info("input_states_1", TensorProto.FLOAT, [2, 1, H]),
         helper.make_tensor_value_info("input_states_2", TensorProto.FLOAT, [2, 1, H])],
        [helper.make_tensor_value_info("outputs", TensorProto.FLOAT, [1, 1, 1, len(VOCAB) + TRAJANJA]),
         helper.make_tensor_value_info("output_states_1", TensorProto.FLOAT, [2, 1, H]),
         helper.make_tensor_value_info("output_states_2", TensorProto.FLOAT, [2, 1, H])],
        initializer=init)
    onnx.save(helper.make_model(g, opset_imports=opset, ir_version=8), str(mapa / "decoder_joint-model.onnx"))
    (mapa / "encoder-model.onnx.data").write_bytes(b"")     # pravi izvoz ima vanjske težine; ovdje prazno
    return mapa
