"""Converts Google's official YAMNet into the ONNX model the application ships.

Runs only in the `yamnet-model` build stage of the Dockerfile (TensorFlow lives there and nowhere else).
Usage: convert_yamnet.py SOURCE_DIR WEIGHTS_H5 OUTPUT_DIR

The ONNX model takes the magnitude spectrogram patches, shape (patches, 96, 257), and returns the class scores,
shape (patches, 521). Framing, windowing and the FFT stay in NumPy (vacation_memories/analysis/audio_classifier.py);
the mel projection, the log and the network are in the graph. The result is checked against the official
waveform-to-scores model, and the scores of a synthetic tone are written to OUTPUT_DIR for the tests of the repository.
"""
import sys
from pathlib import Path

import numpy as np
import onnxruntime
import tensorflow as tf
import tf2onnx
from tf_keras import Model, layers

source, weights, output = (Path(argument) for argument in sys.argv[1:4])
sys.path.insert(0, str(source))
import params as params_lib  # noqa: E402  (the official files, downloaded next to this script's source dir)
import yamnet as yamnet_lib  # noqa: E402

params = params_lib.Params()
bins = 2 ** int(np.ceil(np.log2(round(params.sample_rate * params.stft_window_seconds)))) // 2 + 1

official = yamnet_lib.yamnet_frames_model(params)
official.load_weights(weights)

mel_matrix = tf.signal.linear_to_mel_weight_matrix(
    params.mel_bands, bins, params.sample_rate, params.mel_min_hz, params.mel_max_hz).numpy()
magnitude = layers.Input(shape=(params.patch_frames, bins), name="magnitude")
mel = layers.Dense(params.mel_bands, use_bias=False, trainable=False)
log_mel = layers.Lambda(lambda values: tf.math.log(values + params.log_offset))(mel(magnitude))
scores, _ = yamnet_lib.yamnet(log_mel, params)
model = Model(magnitude, scores)
model.set_weights([mel_matrix, *official.get_weights()])

signature = [tf.TensorSpec([None, params.patch_frames, bins], tf.float32, name="magnitude")]
output.mkdir(parents=True, exist_ok=True)
tf2onnx.convert.from_function(tf.function(lambda values: model(values, training=False)), signature,
                              opset=13, output_path=str(output / "yamnet.onnx"))
(output / "yamnet_class_map.csv").write_bytes((source / "yamnet_class_map.csv").read_bytes())


def official_patches(waveform: np.ndarray) -> np.ndarray:
    """The magnitude patches the official code builds before the network, from its own functions."""
    padded = yamnet_lib.features_lib.pad_waveform(tf.constant(waveform), params)
    window = int(round(params.sample_rate * params.stft_window_seconds))
    hop = int(round(params.sample_rate * params.stft_hop_seconds))
    spectrum = tf.abs(tf.signal.stft(padded, window, hop, fft_length=2 * (bins - 1)))
    return tf.signal.frame(spectrum, params.patch_frames, int(round(params.patch_hop_seconds / params.stft_hop_seconds)),
                           axis=0).numpy()


def tone(seconds: float) -> np.ndarray:
    """A deterministic waveform with no random generator, so the repository's tests can rebuild it exactly."""
    t = np.arange(int(seconds * params.sample_rate)) / params.sample_rate
    return (0.3 * np.sin(2 * np.pi * 440 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))
            + 0.1 * np.sin(2 * np.pi * 3000 * t)).astype(np.float32)


session = onnxruntime.InferenceSession(str(output / "yamnet.onnx"), providers=["CPUExecutionProvider"])
reference = official(tf.constant(tone(3.0)), training=False)[0].numpy()
converted = session.run(None, {"magnitude": official_patches(tone(3.0))})[0]
assert converted.shape == reference.shape and converted.shape[1] == params.num_classes, (converted.shape, reference.shape)
difference = float(np.abs(converted - reference).max())
print(f"largest score difference between the ONNX model and the official model: {difference:.2e}")
assert difference < 1e-4, difference
np.save(output / "yamnet_tone_reference.npy", reference)
print("inputs:", [(i.name, i.shape) for i in session.get_inputs()], "outputs:", [(o.name, o.shape) for o in session.get_outputs()])
