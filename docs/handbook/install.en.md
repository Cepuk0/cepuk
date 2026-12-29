# Installing Cepuk

Cepuk runs on your own computer. Its language model runs there too, so nothing you say to it goes
to a cloud. You need no programming knowledge: one file does the whole installation.

## What your computer needs

| System | Needed |
| --- | --- |
| Windows 10 (22H2) or Windows 11 | graphics card with 6 GB of memory or more, 16 GB RAM |
| Linux | graphics card with 6 GB of memory or more, 16 GB RAM |
| Mac with an Apple processor (M1 or newer), macOS 14 or newer | 16 GB of memory recommended, 8 GB works |

The download is between 3 and 19 GB, depending on the model. The installer checks the computer
before it changes anything. If the computer is too weak, it says so and leaves nothing behind.

## Windows

1. Download the archive from https://github.com/Cepuk0/cepuk/releases/latest and unpack it (right click, “Extract All”).
   Choose a folder where Cepuk may stay.
2. Open the folder `windows` and double-click `Cepuk-Setup.cmd`.
3. Windows may warn about a file from the internet: “More info”, then “Run anyway”.

## Linux and Mac

Unpack the archive, open a terminal in the Cepuk folder and enter:

```
bash install.sh
```

On Linux the installation of Ollama asks for your password.

## What happens then

The installer puts a Python of its own into the Cepuk folder, installs Ollama (the program that
runs the model) if it is missing, and downloads the one model that suits your computer:

| Computer | Model |
| --- | --- |
| graphics card with 6 to 11 GB, or a Mac with 16 GB | `qwen3:8b` |
| graphics card with 12 GB or more, or a Mac with 24 GB | `qwen3:14b` |
| graphics card with 16 GB or more and 32 GB RAM, or a Mac with 32 GB | `qwen3:30b-a3b-instruct-2507-q4_K_M` |
| a weaker computer | `qwen3.5:4b-q4_K_M` |

Then Cepuk starts and the chat opens in the browser. Later you find it here:

```
http://localhost:8000
```

There is also an icon: on the desktop in Windows and on a Mac, among the programs in Linux. Cepuk
starts by itself whenever you log in. If something goes wrong, start the same file again: it
continues where it stopped.

## A computer that is too weak

You can try the smallest model all the same, from 8 GB of memory on:

```
bash install.sh --try-anyway
```

In Windows, in a command window inside the Cepuk folder: `windows\Cepuk-Setup.cmd --try-anyway`.

What to expect, honestly. Without a graphics card the processor does all the work:

- **An answer takes a while.** On a laptop from 2018 (Core i5, 8 GB of memory) we waited from half a
  minute to a minute and a half, on an old MacBook several minutes.
- **Difficult tasks are hardly possible:** long texts, work in many steps, tangled questions. It is
  wrong more often than a large model. Please check what matters.
- **Simple things work:** the shopping list, notes, "remember this" and "when is the rubbish
  collected?", the weather, a short question, a short greeting. Adding to the list is instant.
- **Some patience is needed only once:** you tell it your town and what to remember one time, and from
  then on it knows.

Whether that is worth it is up to you. A minute is too long for some people and perfectly fine for
others, because everything stays at home. Trying costs nothing, and you can remove Cepuk at any time.

## Phone and tablet

Ask Cepuk on the computer: “How do I open you on my phone?”, and answer its question with yes. Then open
`http://localhost:8000/phone` on the computer, point the camera of the phone at the code there and open the
link. From then on the phone knows the way: put the page on its home screen or keep it as a bookmark.

- The phone has to be in the same Wi-Fi as the computer, not in the guest network.
- Each code works for ten minutes and for one device. A device without a code gets nothing to see.
- Windows may ask once whether Python may use the network. Allow it for private networks. If you said no, or were not
  asked, the page with the code tells you after half a minute what to tick.
- On the same page you remove a device, close the way in for all, or allow a phone to control the computer.
  Without that permission it cannot.
- If your router gives the computer a new address, connect the phone once more with a new code.
- What the phone and Cepuk say to each other goes through your Wi-Fi without encryption, so use it in your own network.

If `http: host: 0.0.0.0` stands in your `config/cepuk.yaml`, every device of the network comes in without a
code, as before. Take the line out and restart Cepuk to use the codes.

## Lamps, blinds, heating

If you use [Home Assistant](https://www.home-assistant.io), Cepuk can read and switch its devices.
In Home Assistant open your profile, “Security”, and create a long-lived access token. Write it and
the address into `config/cepuk.yaml` and restart Cepuk:

```
home_assistant:
  url: http://homeassistant.local:8123
  token: "your token"
```

Then just say it: “Which lights are on?”, “Close the blinds in the bedroom.” Before Cepuk switches
something it asks; if you trust it more, it may switch lights, fans and players at once. It never
touches locks and alarm systems. The token is a key to your home: keep this file to yourself.

## Where your data is

Everything Cepuk remembers stays on this computer, in the folder `projects`, in files named
`memory.sqlite`. The internet is used only for what needs it: downloads, the weather forecast
and once a day the question whether there is a new version
(`update: check: false` in `config/cepuk.yaml` turns that off). When a new version is out, Cepuk writes it
into the chat once; answer “yes” and it updates itself.

## Starting, stopping, removing

In Linux and on a Mac, in the Cepuk folder:

```
bash run_agent.sh
bash stop_agent.sh
bash uninstall.sh
```

In Windows, Settings, “Apps”, Cepuk removes it; so does a double click on
`windows\Cepuk-Uninstall.cmd`. You are asked whether your data should stay.
