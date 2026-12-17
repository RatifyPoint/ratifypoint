# RatifyPoint multilingual embeddings

RatifyPoint installs this dependency automatically for local archive search.
The wheel includes a CPU ONNX model, the matching tokenizer and an encoder
manifest. It works offline after installation.

The [multilingual E5 small model](https://huggingface.co/intfloat/multilingual-e5-small)
and its [ONNX conversion](https://huggingface.co/Xenova/multilingual-e5-small)
are distributed under the MIT license. See LICENSE.model for attribution.
The build uses the revision and SHA-256 digests in encoder.json. A source
build reads the files from assets/ or retrieves that exact revision.
Version each change to the bundled files independently of the application.
