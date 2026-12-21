# Uniassist(Bob)

**A French-language student assistant for Université Paris Cité.** Bob helps prospective and current students explore programmes, check course credits and find the right university service. It is an independent prototype.

[Quick start](#quick-start) · [Choose a model](#choose-a-model) · [Architecture](#architecture) · [Tests](#tests) · [Detailed guide](docs/guide.md) · [Guide en français](LISEZ-MOI.md)

![Bob finds the credit value of a biochemistry course and links to the official programme page in offline mode](docs/bob-demo.png)

Bob can answer catalogue questions **offline, without an API key**. An optional language model helps interpret open-ended questions and draft answers from retrieved passages. The November 2026 snapshot covers **201 catalogue entries** and indexes **77,139 passages**. Course detail varies by programme.

## Quick start

Use Python 3.12 or 3.13 with SQLite FTS5 and JSON support. The basic installation uses only the standard library. The commands below assume a fresh directory on macOS or Linux and an authenticated GitHub CLI with repository access.

The [v0.1.0 release](https://github.com/Imadioda/Uniassist-Bob/releases/tag/v0.1.0) includes **`uniassist-10.zip`** (144 MiB). This required archive contains the catalogue engine, reference data and search indexes. GitHub's automatic source download contains only the app.

```bash
gh repo clone Imadioda/Uniassist-Bob
cd Uniassist-Bob
gh release download v0.1.0 --pattern uniassist-10.zip
python3 -m venv .venv
source .venv/bin/activate
```

The runtime contains Python code. Verify it against [runtime.sha256](runtime.sha256) before extracting. On Linux, replace `shasum -a 256` with `sha256sum`.

```bash
shasum -a 256 -c runtime.sha256 && python -m zipfile -e uniassist-10.zip ..
python lancer.py --local
```

If you prefer the browser, download the source and the runtime from the same release. Extract the source, place `uniassist-10.zip` next to `lancer.py` and start at the virtual environment step above. The resulting `uniassist-10/` and source directories should be siblings. For another location, see [server options](docs/guide.md#server-options).

Open [127.0.0.1:8765](http://127.0.0.1:8765), click **Discuter avec Bob** and try the first question below. Stop the server with Ctrl+C.

| Try asking Bob in French | What to look for |
| --- | --- |
| Combien de crédits ECTS rapporte l’UE Structure des biomolécules ? | **2 ECTS** and a link to the Bioinformatics programme |
| J’hésite entre un BUT informatique et une licence informatique. Que me conseilles-tu ? | Guidance on the two study paths |
| Où puis-je consulter les horaires des bibliothèques ? | A link to the university library opening hours |

## Choose a model

Run `python lancer.py` in an interactive terminal. On macOS, you can also double-click [Lancer Bob.command](Lancer%20Bob.command) and use the address it prints.

1. Select a provider below, or enter `0` for local search.
2. Paste your **own key** at the terminal prompt. Input is visible, so avoid screen sharing. You can also set the provider's environment variable before launch.
3. Pick a number or enter a model ID. Bob checks that the model can return a short JSON answer with a citation. This uses provider quota.

| Menu | Provider | Optional environment variable |
| --- | --- | --- |
| 1 | Google Gemini | `GEMINI_API_KEY` |
| 2 | OpenAI | `OPENAI_API_KEY` |
| 3 | Anthropic Claude | `ANTHROPIC_API_KEY` |
| 4 | Mistral AI | `MISTRAL_API_KEY` |
| 5 | Compatible HTTPS Chat Completions endpoint | `UNIASSIST_CHAT_API_KEY` for a configured endpoint |

**Gemini Auto Flash** is available when Google lists eligible Flash models. Press Enter or type `A` at the model prompt. Bob tests candidates in order and can change models after a missing model or repeated service errors. Choose a specific model to keep it fixed. See [retry behaviour and provider settings](docs/guide.md#choose-an-api-and-model).

To reuse a provider and model, copy [config.example.toml](config.example.toml) to `config.toml`, edit `provider` and `model`, then run `python lancer.py --config`. Leave `model = ""` for Gemini Auto Flash. **Keep keys out of both files.** See [configuration examples](docs/guide.md#optional-fixed-configuration) for custom endpoints.

## Architecture

```mermaid
flowchart TD
    UI["Browser · HTML, CSS and JavaScript"] --> Server["lancer.py · local HTTP server and sessions"]
    Server --> Plan["dialogue.py and moteur.py · intent and context"]
    Server -->|Feedback| Storage["Local SQLite database"]
    Plan --> Rules["Catalogue, FAQs and student services"]
    Plan --> Search["SQLite BM25 and optional E5 retrieval"]
    Plan -.->|Optional interpretation| API["Selected model API"]
    Search -.->|Relevant excerpts| API
    Rules --> Response["Answer and source links"]
    Search --> Response
    API --> Check["JSON and citation checks"]
    Check --> Response
    Response --> UI
```

For a credit question, Bob can read the module record directly. A follow-up such as *Et au deuxième semestre ?* can reuse the selected programme. For broader questions, Bob retrieves passages and can ask the chosen model to draft an answer. The server validates citation indices and checks numbers in cited drafts against the excerpts. Links come from the catalogue.

| Area | Entry points |
| --- | --- |
| Chat interface, local mode and feedback | [web/](web/), [feedback.py](feedback.py) |
| HTTP routes, sessions and input checks | [lancer.py](lancer.py), [privacy.py](privacy.py) |
| Follow-ups, routing and response style | [moteur.py](moteur.py), [dialogue.py](dialogue.py) |
| Degree matching, coursework and student services | [orientation.py](orientation.py), [catalogue_v2.py](catalogue_v2.py), [services.py](services.py) |
| Search and optional [semantic ranking](docs/guide.md#optional-semantic-search) | [local_index.py](local_index.py), [hybrid.py](hybrid.py) |
| Model menu, credentials and validation | [choix_modele.py](choix_modele.py), [providers.py](providers.py), [fournisseur.py](fournisseur.py) |
| Gemini requests and Auto Flash selection | [gemini_api.py](gemini_api.py) |
| Shared catalogue engine and answer prompt | `uniassist-10/scripts/chat_catalogue.py` and `chat_gemini.py` in the release archive |

## Tests

```bash
# Provider and menu tests work with the source checkout alone.
python -m unittest -v test_providers test_menu test_gemini

# The complete suite requires the extracted runtime.
python -m unittest -v
```

The suite simulates provider responses and needs no credentials. It covers session isolation, HTTP validation, course links, privacy filters, model failures and follow-up questions. The [evaluation guide](docs/guide.md#tests) also explains how to replay [40 student questions](evaluation/questions.txt) and run [200 catalogue checks](evaluation/v2/controle.json).

## Privacy and limitations

- The server binds to `127.0.0.1` for local use. The browser receives a local request token. Only the server sends your key to the selected provider.
- Online requests can include questions, preferences, current selections and relevant excerpts. Select **Questions en local** for subsequent local questions. Start a new conversation to clear prior selections before going online again. Avoid personal information.
- Up to six conversations stay in memory. Idle sessions expire on the next conversation request after 30 minutes. Feedback persists separately in `retours.sqlite3` and can be emailed when SMTP is configured.
- The catalogue is a snapshot. Answers can be incomplete or incorrect. Check deadlines, fees and admission requirements with the linked university sources. Bob has no access to individual application decisions.

[Installation and troubleshooting](docs/guide.md#troubleshooting) · [Preparing a release](docs/guide.md#release-checklist)
