# When something does not work

## Cepuk does not answer

1. Open `http://localhost:8000/healthz` in the browser of the computer Cepuk runs on. If you see
   `{"ok":true…`, Cepuk is running and the model is the one that is silent: check that Ollama has
   been started.
2. If the page does not open, start Cepuk: `bash run_agent.sh` in the Cepuk folder (Linux, Mac), or
   log out of Windows and in again.
3. If it still does not start, the reason is in the logs: the file `Cepuk/server.log` inside the
   Cepuk folder, at the end.

## Cepuk cannot hear your voice

1. Press the button “Microphone” once, speak, and press it again.
2. The browser asks whether the page may use the microphone: allow it. If you said no earlier, click
   the icon left of the address and change the permission.
3. Browsers give a page the microphone only on the computer itself (`http://localhost:8000`) or over
   a secure `https://` address. On a phone without `https://` the button cannot work.
4. Speech recognition is a service of its own that the installation does not bring along. Its address
   belongs in `config/cepuk.yaml` under `models: stt:`, that of speech output under `tts:`. Without an
   address the page does not show the voice buttons.

## Cepuk is slow

The model decides the speed. On a computer without a suitable graphics card only `qwen3.5:4b-q4_K_M` is
bearable. Another model is chosen with the line `model_profile:` in `config/cepuk.yaml`; all profiles
are explained in `config/cepuk.example.yaml`. A profile needs its model: `ollama pull qwen3.5:4b-q4_K_M`
downloads it. Then restart Cepuk. The very first answer after a pause always takes longer, because
the model is loaded into memory.

After a talk has been quiet for a while, Cepuk may think about it once more, at most three times a day,
and come back to it when something important was missed. `think: between_talks: false` in
`config/cepuk.yaml` turns that off; it saves work on a slow computer.

## Cepuk forgot something

Its memory is in the folder `projects`, in files named `memory.sqlite`. As long as you do not delete
that folder, the memory is there; an update never touches it. If Cepuk suddenly knows nothing at all,
it was probably started from another folder. To keep a copy, stop Cepuk and copy the folder
`projects` to another disk.

## Moving a file to the trash

Ask “what is filling my disk?” and then name the file: “delete the old installer from my downloads”. Cepuk
shows which file it found, its size and its date, and moves it to the trash only after your “yes”. One file
at a time, no folders, and only the owner can ask for it. It does not delete your files for good: the space
is free once you empty the trash yourself, and until then the file can be put back.

## Controlling the computer

Tell Cepuk what you want in your own words: “switch the computer off at 23:00”, “restart in ten minutes”,
“open Firefox”, “open my downloads”, “volume 30”, “mute”, “lock the screen”. A planned switch-off is
taken back with “cancel”. Cepuk must be running at the chosen time; if the computer was asleep then,
nothing happens later. Windows and macOS keep the computer on when a program still has unsaved work.

- **Cepuk says that controlling the computer is switched off.** Write this into `config/cepuk.yaml` and restart Cepuk:

  ```yaml
  computer:
    control: true
  ```

  New installations have it already. `control: false` turns it off. Whoever may write to this Cepuk can
  use it, also from other devices if you opened Cepuk to your home network.
- **The Mac asks for permission.** Before the first switch-off macOS asks whether Cepuk may control
  “System Events”. Allow it. Later you find it in the system settings under Privacy & Security, Automation.
- **“The system does not allow me to do that” on Linux.** Another person is still logged in, or the
  administrator has forbidden it.
- **You mean a computer in another room.** Cepuk controls only the one it runs on.

## Sharing experience with friends (Mesh)

Cepuks of friends can give each other checked experience: what went wrong, what helped, how to check
it. Mesh is off until you turn it on, and every card is shown to you before it leaves. It travels
through a private git repository that belongs to you and your friends, not through us.

1. One of you creates an empty **private** repository, for example on GitHub, and gives the others
   permission to write to it.
2. On every computer Cepuk runs on, git has to be installed and able to open that repository without
   asking for a password. Try it: `git ls-remote ADDRESS` has to answer without a question.
3. Put the address into `config/cepuk.yaml` and restart Cepuk:

   ```yaml
   mesh:
     remote: https://github.com/you/our-mesh.git
     house: north        # the name your friends see; better not your family name
   ```

4. Tell Cepuk: “Turn Mesh on”. Then tell it a case in your own words and ask for a card. It leaves only
   after your yes, with the next exchange, once an hour.

Cards from friends are never run as a program. Cepuk first tries the advice itself and does not use it
if it turns out wrong or dangerous. “How is Mesh doing?” shows what was sent and received; “Turn
Mesh off” stops it.

## Nothing helps

Tell us on GitHub: https://github.com/Cepuk0/cepuk/issues. If the installation failed, there is a file
`Cepuk-install-report.txt` on your desktop. Your name is taken out of it, but have a look yourself
before you share it.
