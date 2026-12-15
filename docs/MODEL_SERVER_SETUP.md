# Model server setup

Gwendolyn was tuned and tested with **Gemma 4 12B StyleTune** ([Gryphe/Gemma-4-12B-StyleTune](https://huggingface.co/Gryphe/Gemma-4-12B-StyleTune), Apache-2.0), quantized to **Q4_K_M** and served by llama.cpp's `llama-server`. Her prompts, reply lengths and JSON level cues were tuned against this model. Other models can work but are untested.

You need an NVIDIA GPU with about **10 GB of free VRAM** for the Q4_K_M model with a 16K context. With less VRAM, lower `-ngl` in `START_MODEL.bat` to keep some layers on the CPU. This is slower, but it works.

Keep the server on `127.0.0.1`. Never expose an unprotected model server to your network.

## 1. Get llama.cpp

Download a current Windows build from the [llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases). For NVIDIA cards, choose the `cuda` build and its matching `cudart` package. Extract both into a `llama.cpp` folder inside the Gwendolyn folder, so that `llama.cpp\llama-server.exe` exists.

## 2. Get the model

### Option A: download a ready-made GGUF (easiest)

The community repository [mradermacher/Gemma-4-12B-StyleTune-GGUF](https://huggingface.co/mradermacher/Gemma-4-12B-StyleTune-GGUF) has quantized files. Download `Gemma-4-12B-StyleTune.Q4_K_M.gguf` into a `models` folder inside the Gwendolyn folder.

This is a third-party conversion. Check the file size and the repository's notes before you use it.

### Option B: quantize it yourself

You need Python, Git and about 40 GB of free disk space.

```powershell
git clone https://github.com/ggml-org/llama.cpp
cd llama.cpp
python -m pip install -r requirements.txt
pip install -U "huggingface_hub[cli]"
huggingface-cli download Gryphe/Gemma-4-12B-StyleTune --local-dir ..\StyleTune-hf
python convert_hf_to_gguf.py ..\StyleTune-hf --outtype bf16 --outfile ..\models\Gemma-4-12B-StyleTune.bf16.gguf
```

Then quantize the BF16 file with `llama-quantize.exe` from your llama.cpp release folder:

```powershell
.\llama-quantize.exe ..\models\Gemma-4-12B-StyleTune.bf16.gguf ..\models\Gemma-4-12B-StyleTune.Q4_K_M.gguf Q4_K_M
```

You can delete the BF16 file and the `StyleTune-hf` folder afterwards.

## 3. Start it

Run `START_MODEL.bat` and leave its window open. It expects these two files:

- `llama.cpp\llama-server.exe`
- `models\Gemma-4-12B-StyleTune.Q4_K_M.gguf`

If your files are somewhere else, create `model_paths.cmd` beside the launcher. Git does not track this file.

```bat
set "LLAMA_SERVER=D:\llama.cpp\llama-server.exe"
set "MODEL=D:\Models\Gemma-4-12B-StyleTune.Q4_K_M.gguf"
```

The launcher uses the settings Gwendolyn was tested with:

| Setting | Value | What it does |
|---|---|---|
| Context | 16K, q8_0 KV cache | Fits her system prompt and the live Vector state |
| `--jinja` | on | Uses Gemma 4's own chat template, which carries tool calls and JSON |
| `--reasoning off` | on | Turns off thinking, so voice replies start quickly |
| Sampler | top-k 40, top-p 0.95, min-p 0.05 | The settings her phrasing was tuned on |
| Port | `127.0.0.1:8091`, alias `gwendolyn` | Matches `config.example.json` |

If an older llama.cpp build rejects a flag (`--reasoning` or `-fa on`, for example), update llama.cpp or remove that flag.

### Optional: speculative drafting

Gwendolyn's tests used an MTP drafter (`mtp-gemma-4-12B-it.gguf`) with `--spec-type draft-mtp`. It made replies faster, not better. Only some llama.cpp builds support it. If yours does, set `DRAFT` in `model_paths.cmd` to the drafter's path; otherwise leave it empty.

## 4. Point Gwendolyn at it

`config.example.json` already contains these settings (setup copies it to `config.json`):

```json
{
  "llm_backend": "openai",
  "openai_base": "http://127.0.0.1:8091/v1",
  "openai_model": "gwendolyn"
}
```

Then run `CHECK_SETUP.bat`. It reads `/v1/models` and sends no prompt.

## Using a different model

Gwendolyn needs a model with reliable tool calling that follows a JSON schema. To try another model, change the paths above, or use Ollama with `"llm_backend": "ollama"` plus `ollama_base` and `ollama_model`. Smaller models are more likely to confuse a proposal with an action that has already been carried out, so watch Vector's own display during your first sessions.
