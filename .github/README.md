<p align="center"><img src="pictures/banner.jpg" alt="Cepuk — an AI assistant that lives in your home"></p>

<p align="center"><b>English</b> · <a href="README.de.md">Deutsch</a> · <a href="README.ru.md">Русский</a></p>

**A home AI that lives on your own computer, understands you through its language model, remembers
what matters to you — and says so when its understanding ends.**

> [!IMPORTANT]
> **Slow without a good graphics card.** Cepuk thinks on your own computer, not in a data centre. On
> weak hardware it is **very slow today**: one answer takes from half a minute to several minutes, and
> difficult tasks are hardly possible. It may become much faster one day, but it is not yet. For a real
> conversation you need a graphics card with 6 GB of memory or more, or a Mac with an Apple processor;
> longer tasks take their time there too.

[**Download**](https://github.com/Cepuk0/cepuk/releases/latest) ·
[Install step by step](../docs/handbook/install.en.md) ·
[Watch the film](https://www.youtube.com/shorts/zZHdcl5PJ0E) ·
[Questions and ideas](https://github.com/Cepuk0/cepuk/issues)

<p align="center"><img src="pictures/chat-en.jpg" alt="Three chats: Cepuk asks before it switches the computer off, remembers a favourite tea, and fills the shopping list"></p>

<sub>Real answers of Cepuk 1.1, given by a large model on a home computer; the number under each answer is
how long it took. With a smaller model the answers are simpler. How fast it is depends on your
graphics card.</sub>

## Why another assistant

- **It is yours.** The model runs on your computer. Conversations and memory stay there: no account,
  no subscription, no cloud, no telemetry.
- **You talk the way you talk.** The model works out what you mean, the program around it only
  carries things out. Unsure, Cepuk asks one question instead of saying “unknown command”.
- **It does not pretend.** “Done” is said only for what the program really did. Before it deletes
  something or switches the computer off, it shows what that means and waits for your yes.
- **English, German and Russian**, in one and the same chat.

## What it can do

| | |
| --- | --- |
| **Remember** | Facts about you and your home, your corrections, whole conversations. Ask what it knows, or tell it to forget. |
| **Files** | Look into a folder, answer from a document (text, PDF, Word, Excel), write, translate, tidy up. |
| **Pictures** | Send a photo or a screenshot: it reads the text and says what the picture shows, if the model on your computer can see. |
| **Your computer** | “Switch the computer off at 23:00”, “open Firefox”, “quieter”. It asks before it switches anything off. |
| **Every day** | Notes, shopping list, weather with a hint what to wear. |
| **Home Assistant** | Reads what your devices say, switches lights, blinds and heating after your yes. Locks and alarms stay with you. |
| **Voice** | Once you connect services for speech recognition and speech output. |
| **Cepuk Mesh** | Experimental and off at first: homes share *checked experience*, never personal data. You see every card before it leaves. |
| **Plugins** | For your own devices and programs: [docs/PLUGINS.md](../docs/PLUGINS.md). |

## Install

| System | Needed |
| --- | --- |
| Windows 10 (22H2) or Windows 11 | graphics card with 6 GB of memory or more, 16 GB RAM |
| Linux | graphics card with 6 GB of memory or more, 16 GB RAM |
| Mac with an Apple processor, macOS 14 or newer | 16 GB of memory recommended, 8 GB works |

**A weaker computer?** With 8 GB of memory or more you can try the smallest model. Honestly: an answer
takes from half a minute to several minutes, and difficult tasks are hardly possible. The shopping
list, notes, the weather, "remember this" and short questions work. Whether that is enough is up to
you: [how to do it and what to expect](../docs/handbook/install.en.md).

1. Download `Cepuk-….zip` from the [newest release](https://github.com/Cepuk0/cepuk/releases/latest) and unpack it to where
   Cepuk may stay.
2. **Windows:** open the folder `windows` and double-click `Cepuk-Setup.cmd`.
   **Linux and Mac:** run `bash install.sh` in the folder.
3. The chat opens in your browser.

The installer checks the computer first, sets up [Ollama](https://ollama.com) if it is missing and
downloads the one model that suits your computer (3 to 19 GB). Later versions come with one click;
each is signed, and Cepuk returns to the old one if the new one does not start.

Something does not work? [Help](../docs/handbook/help.en.md) or an
[issue](https://github.com/Cepuk0/cepuk/issues/new/choose).

## What goes over the internet

Only this: the downloads of the installation, the weather forecast, once a day the question whether
there is a new version (`update: check: false` turns it off), and Mesh if you turn it on.

## Where it stands

Cepuk is young. A small model misunderstands now and then, and the first answer after a pause takes
longer. When it gets you wrong, say so: it keeps the correction. We have tried it least on Macs with an
Apple processor and on Windows with a graphics card: tell us how it goes there. Cepuk has no login of its own, so
leave it inside your home network and never put it on the open internet.

## For developers

Python (FastAPI), one SQLite file for the memory, plain HTML pages, a local model through Ollama. No
agent framework. Start with [how it works inside](../docs/ARCHITECTURE.md), then the
[map of all modules](../docs/CODE_MAP.md) and the
[commented settings](../config/cepuk.example.yaml).
Taking part: [CONTRIBUTING.md](../CONTRIBUTING.md) · weaknesses: [SECURITY.md](../SECURITY.md).

## Licence

Code: [Apache License 2.0](../LICENSE) · documentation: [CC BY 4.0](../docs/LICENSE-docs.md) · name,
logo, film and sounds: [BRAND.md](../BRAND.md) · components of others:
[THIRD_PARTY.md](../THIRD_PARTY.md) · weather data by [Open-Meteo.com](https://open-meteo.com/).

*Cepuk* is the sound of a single drop falling onto metal.
