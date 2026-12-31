# Cepuk

**A home AI that lives on your own computer, understands you through its language model, remembers
what matters to you — and says so when its understanding ends.**

<img src="web/brand/icon_clear_192.png" alt="The Cepuk logo: a drop inside a ring" width="96">

*Cepuk* is the sound of a single drop falling onto metal.

> **Before you install:** Cepuk does all the thinking on your own computer. Without a good graphics card it
> is **very slow today**: one answer takes from half a minute to several minutes. It may become much
> faster one day, but it is not yet.

## What it is

- **Not a command bot.** You talk the way you talk. The model works out what you mean; the program
  around it only carries things out. Unsure, Cepuk asks one question instead of saying “unknown
  command”.
- **Private.** The model runs on your computer. Conversations and memory stay there: no account, no
  cloud, no telemetry.
- **Honest.** Cepuk says “done” only for what the program really did, and shows what would be lost
  before it deletes anything.
- **Multilingual.** English, German and Russian, in one and the same chat.

## What it can do

- **Remember.** Facts about you and your home, corrections you make, whole conversations. Ask what it
  knows, tell it to forget; it shows what would go and waits for your yes.
- **Work with files.** Look into a folder, answer from a document (text, PDF, Word, Excel), write,
  translate, tidy up. It looks first and then finishes the task.
- **Excel.** It looks at the formulas of your table and names what is odd, and makes a real Excel file with
  formulas and a chart, with a download button right below the answer.
- **Workshop.** For what it has no tool for, it writes a small program, runs it in a closed place on your computer,
  reads the errors and corrects itself: evaluate a big table, convert files, a page that works as an app. You get
  the files with a download button. The closed place sees only copies of the files you talk about and has no internet.
- **Find out what fills the disk**, and move a file you name into the trash after your yes.
- **Everyday help.** Notes, shopping list, weather with a hint what to wear.
- **Control the computer it runs on.** “Switch the computer off at 23:00”, “open Firefox”, “quieter”,
  “lock the screen”: on Windows, Mac and Linux. Before it switches anything off it asks you.
- **Learn from its mistakes.** When you correct it, it keeps the lesson; at night it reads through the
  day and looks for its own slips.
- **Home Assistant**, once you give it the address and a token: it reads what your devices say and
  switches lights, blinds, heating and more after your yes. Locks and alarm systems stay with you.
- **Voice**, once you connect services for speech recognition and speech output.
- **Cepuk Mesh** (experimental, off until you turn it on): Cepuks in different homes share *checked
  experience* with each other, never personal data. Every card is shown to you before it leaves.
  How to set it up: [docs/handbook/help.en.md](docs/handbook/help.en.md#sharing-experience-with-friends-mesh).
- **Plugins** for your own devices and programs: [docs/PLUGINS.md](docs/PLUGINS.md).

## Install

| System | Needed |
| --- | --- |
| Windows 10 (22H2) or Windows 11 | graphics card with 6 GB of memory or more, 16 GB RAM |
| Linux | graphics card with 6 GB of memory or more, 16 GB RAM |
| Mac with an Apple processor, macOS 14 or newer | 16 GB of memory recommended, 8 GB works |

- **Windows:** open the folder `windows` and double-click `Cepuk-Setup.cmd`.
- **Linux and Mac:** `bash install.sh` in this folder.

The installer checks the computer before it changes anything, installs
[Ollama](https://ollama.com) if it is missing, downloads the one model that suits your computer and
opens the chat. `--try-anyway` tries the smallest model on a weaker computer.

**On the phone and tablet** Cepuk opens in the browser over your home Wi-Fi. Ask Cepuk how, and it shows a code
for the camera of the phone; devices without a code stay outside. For Android there is also an app, which your own
Cepuk gives out: with a helper on top of other apps and the screen of your Windows computers on the phone. More:
[phone app and other computers](docs/handbook/help.en.md#the-phone-app-and-your-other-computers).

Everything step by step: [English](docs/handbook/install.en.md) ·
[Deutsch](docs/handbook/install.de.md) · [Русский](docs/handbook/install.ru.md).
When something does not work: [English](docs/handbook/help.en.md) ·
[Deutsch](docs/handbook/help.de.md) · [Русский](docs/handbook/help.ru.md), or ask on
[GitHub](https://github.com/Cepuk0/cepuk/issues).

## What goes over the internet

Only this: the downloads of the installation, the weather forecast, once a day the question whether
there is a new version (`update: check: false` turns it off), and Mesh if you turn it on. New
versions are signed; Cepuk checks the signature before it installs one, and goes back to the old
version if the new one does not start.

## How it is built

A small web server in Python (FastAPI), one SQLite file for the memory, plain HTML pages, a local
model through Ollama. No framework for agents. The way of a message:

1. the model reads it and says what the person wants (`skills_registry_runtime.py`);
2. what the program can do itself (a note, the weather, the memory) it does and answers with facts;
3. everything else goes to the conversation with the model, which may look into files first, plan
   actions and hand a request back to the program (`llm_runtime.py`, `chat_llm_runtime.py`);
4. whatever could destroy something waits for a yes (`trust_policy_runtime.py`).

How it works inside: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
[docs/CODE_MAP.md](docs/CODE_MAP.md) lists every module with one line on what it is for; all settings
are explained in [config/cepuk.example.yaml](config/cepuk.example.yaml).

## Taking part

[CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) · [questions](https://github.com/Cepuk0/cepuk/issues)

## Licence

- Code: [Apache License 2.0](LICENSE)
- Documentation and experience cards: [CC BY 4.0](docs/LICENSE-docs.md)
- The name *Cepuk*, the logo, the intro film and the sounds are the brand of the project:
  [BRAND.md](BRAND.md)
- Components of others keep their own licences: [THIRD_PARTY.md](THIRD_PARTY.md).
  Weather data by [Open-Meteo.com](https://open-meteo.com/).
