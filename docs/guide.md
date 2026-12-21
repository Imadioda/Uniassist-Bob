# Running and evaluating Bob

[Back to the README](../README.md) · [API and model](#choose-an-api-and-model) · [Fixed configuration](#optional-fixed-configuration) · [Semantic search](#optional-semantic-search) · [Tests](#tests) · [Troubleshooting](#troubleshooting)

Run the commands below from the repository root, with the virtual environment active and the matching runtime extracted as described in the [quick start](../README.md#quick-start).

## Server options

If the runtime lives elsewhere, set `export UNIASSIST_PROJET="/absolute/path/to/uniassist-10"` for the server and tests. For one launch, `--projet` overrides that path. The following example also selects a different port and skips opening the browser.

```bash
python lancer.py --local --projet "/absolute/path/to/uniassist-10" --port 8780 --sans-navigateur
```

## Choose an API and model

**No file edits are needed.** Double-click [Lancer Bob.command](../Lancer%20Bob.command) on macOS, or run the following command from the repository root in an interactive terminal.

```bash
python lancer.py
```

1. **Choose a provider.** Enter a number from the table below. Choose `0` for the offline catalogue.
2. **Enter your own API key.** The terminal shows the key as you type or paste it. Avoid screen sharing. Bob trims surrounding whitespace and invisible padding, then asks again if the key still contains spaces. If the matching environment variable is set, Bob uses it. At a blank key prompt, press Enter to go back.
3. **Choose a model.** Bob asks the selected provider for candidate text models. Enter a number or an exact model ID. If the account cannot list models, enter the ID manually. A manual selection stays fixed for the session. Bob checks the JSON and citation format with a short question. This can consume quota. The browser opens after validation.

| Choice | Provider and API reference | Optional environment variable |
| --- | --- | --- |
| 1 | [Google Gemini](https://ai.google.dev/api/models) | `GEMINI_API_KEY` |
| 2 | [OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) | `OPENAI_API_KEY` |
| 3 | [Anthropic Claude Messages](https://platform.claude.com/docs/en/api/messages/create) | `ANTHROPIC_API_KEY` |
| 4 | [Mistral AI](https://docs.mistral.ai/inference/conversations/structured-output/json-mode) | `MISTRAL_API_KEY` |
| 5 | Custom HTTPS Chat Completions API | `UNIASSIST_CHAT_API_KEY` for a configured endpoint only |

**Gemini Auto Flash.** Press Enter or type `A` when the menu offers it. Bob filters Google's catalogue for `generateContent` support and checks the Flash models listed in [gemini_api.py](../gemini_api.py) in order. The first model to return a valid sample answer with a citation starts the session. A listing alone does not guarantee generation access. Google publishes [free-tier pricing](https://ai.google.dev/gemini-api/docs/pricing) for these models. Check your project's billing tier and [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits) in AI Studio. Tests and retries use quota.

During chat, a missing model (404) can trigger an immediate switch in Auto Flash. Temporary 502, 503 and 504 errors trigger delayed retries within the request timeout. After repeated errors, Auto Flash can try the next candidate and keep it for later questions. A generation makes at most three attempts. A manually selected model stays fixed even during retries. Authentication, permission and quota errors stop the current attempt sequence.

At the model prompt, type `/mini` to filter by name, `/` to clear the filter, or `+` and `-` to change pages. Use `K` for another key, `R` for another provider or `0` for local mode. If validation fails, you can try another model. To switch after startup, stop the server with Ctrl+C and restart.

For option 5, use a trusted full HTTPS endpoint. Bob always asks for a fresh key for a manually entered address. The adapter uses bearer authentication, non-streaming system and user messages, and `response_format = {"type":"json_object"}`. It expects a JSON string in `choices[0].message.content` and `finish_reason = "stop"`.

The macOS shortcut picks an available port. Use the URL printed in your terminal. The former `Tester Gemini.command` shortcut opens the same menu.

### Optional fixed configuration

To reuse a provider and model, copy [config.example.toml](../config.example.toml) once and edit **`config.toml`** in the repository root. This file is ignored by Git. Keep credentials out of both files.

```bash
cp config.example.toml config.toml
```

Set `provider` to `gemini`, `openai`, `anthropic`, `mistral` or `chat-completions`. Copy the model ID from a successful menu run. Only Gemini permits an empty model in fixed configuration. An empty value enables Auto Flash. `GEMINI_MODEL` overrides the Gemini ID.

```toml
provider = "gemini"
model = "gemini-3.5-flash-lite"
```

For a custom API, replace the entire example above and fill in both placeholders.

```toml
provider = "chat-completions"
model = "your-model-id"
endpoint = "https://api.example.org/v1/chat/completions"
```

```bash
python lancer.py --config --diagnostic
```

`--config` skips the menu. It uses the matching environment variable or the visible terminal prompt. A failed model check falls back to local search. In a non-interactive process the launcher defaults to fixed configuration. Use `--menu` to force the picker or `--local` to bypass all model calls. Bob does not read `.env` files. Never paste secrets into the chat, source code, shell commands or issues.

## Optional semantic search

The default lexical search works offline. E5 adds local multilingual similarity search, independently of the model used for writing answers. The runtime already contains matching vectors. These commands install the encoder on platforms with compatible Python packages.

```bash
python -m pip install -r ../uniassist-10/requirements-semantic.txt
python ../uniassist-10/scripts/prepare_semantic.py --model-only
python lancer.py --local --diagnostic
```

The preparation script downloads the pinned files on first use and verifies their checksums. A free-text query such as *Quels espaces de travail près du campus ?* should report `BM25 + E5` in the terminal. If the optional dependencies, model files or vectors are missing, search falls back to `BM25`. The first hybrid query may take longer while the encoder loads.

On Intel macOS, if pip cannot find a compatible ONNX Runtime wheel, use a separate Conda environment instead. Run these commands in a new terminal from the repository root.

```bash
conda create -n bob-e5 --override-channels -c conda-forge python=3.12 numpy=2.5.5 onnxruntime=1.22.2 pip
conda activate bob-e5
python -m pip install "tokenizers==0.22.2"
python ../uniassist-10/scripts/prepare_semantic.py --model-only
python lancer.py --local --diagnostic
```

## Tests

```bash
python -m unittest -v test_providers test_menu test_gemini
python -m unittest -v
python evaluation/v2/rejouer.py
python evaluation/v2/mesurer.py example --faq-prefix
```

The first command tests the menu and provider settings with simulated API responses and no runtime. The remaining commands need the extracted runtime. They use local data and simulated model responses. No API credentials are required.

- The full suite checks the HTTP interface, session isolation, follow-ups, catalogue links, privacy filters and model failures.
- [The 40 example questions](../evaluation/questions.txt) include an ongoing conversation in questions 26–30. The replay writes `evaluation/v2/nouveau40.jsonl`.
- [The 200 catalogue checks](../evaluation/v2/controle.json) compare expected facts, words and source links. Results go to `evaluation/v2/example.jsonl`. The FAQ samples contain 40-character prefixes that can end mid-word. The flag accepts those prefixes. Omit it to reproduce the original whole-word scoring. These checks do not measure conversational quality.

To exercise the actual HTTP server, start it first and run `python evaluation/v2/http40.py 8765` in a second terminal, replacing `8765` with the port shown at startup. This uses the server's selected mode and **can incur API costs**. Output files are ignored by Git and repeated runs can replace them.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `chat_catalogue.py introuvable` | Point `--projet` to the directory containing `scripts/`, `uniassist/` and `data/`. |
| Catalogue opens but document search fails | Restore the matching runtime. Editing the input files invalidates the search index checksums. |
| Server shows `catalogue local` after API startup | Check the selected model, endpoint, access and quota. Review the validation status in the terminal. |
| Gemini returns 404 or 503 | For 404 check the exact model ID and generation support. For 503 try Auto Flash or wait until the service recovers. See [Google's API error guide](https://ai.google.dev/gemini-api/docs/api-errors). |
| Gemini returns 429 | Check the project's rate limits in AI Studio. All keys in one project share its quota. |
| `Address already in use` | Use `python lancer.py --local --port 8780` and open the printed URL. |

## Release checklist

1. From this repository, package a complete, trusted snapshot with `python tools/package_runtime.py --projet "/path/to/uniassist-10"`. The [packaging script](../tools/package_runtime.py) uses an explicit file list. It skips backups, collection caches, user feedback and local settings.
2. When publishing a new runtime, run `cp dist/uniassist-10.zip.sha256 runtime.sha256`. Test the new archive in a clean workspace before tagging the matching code.
3. Review the catalogue text, public contact details, brand assets and redistribution permissions. Attach `uniassist-10.zip` and its checksum to the matching GitHub release. Update the version and download links in the README. Keep restricted data accessible only to authorised users.
4. Review `git status --short` and `git diff --cached --stat` before committing. Keep keys, local configuration, feedback, generated answers and archives outside Git. [The ignore rules](../.gitignore) apply to untracked files. If a key has been exposed, revoke it and issue a replacement.
