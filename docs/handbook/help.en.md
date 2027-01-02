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

## Checking or making an Excel table

Attach the `.xlsx` file with the paper clip and ask in your own words: “are the formulas right?” Cepuk names the
cells whose formula does not fit its neighbours or leaves out a value. Then say “put it right and add a chart”,
and after your “yes” it makes a new file with formulas and a chart. Your old file stays as it is. It also works
without a file: “make a table with the points P1 to P5, target, actual and deviation”.

The finished file stands right below the answer, with a “Download” button. If there is no button, there is no file
either: ask once more. Always check important calculations yourself. Pictures, old charts and macros do not come
along into the new file; Cepuk tells you when that happens.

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

## The icon on top of the screen (Windows)

Switch on “Icon on top of the screen” under ⚙ at the computer Cepuk runs on.

- **Write without opening anything.** Rest the mouse on the icon: a speech bubble appears beside it with
  Cepuk's last words and the line “Write a message”. Ctrl+Alt+Space opens it from any program. Enter
  sends, Shift+Enter begins a new line, Esc closes the bubble.
- **Listen to the answer.** The loudspeaker beside the line switches reading aloud on and off. It is the
  voice of Windows, without the internet; words still to come are paler. You add other languages in the
  Windows settings under “Speech”.
- **The drop in the icon.** It shimmers while Cepuk thinks. Green: he wrote something by himself.
  Orange: he waits for your yes or no. Red: something keeps him from working; rest the mouse on the icon
  and he says what. If he can mend it himself, there is a button “Fix it”.
- **Ask about the open window.** The eye beside the line opens the window you work in to Cepuk; the bubble
  names it. Ask, for example, “where do I change the paper size here?”, and he reads the window and helps.
  He looks only when your question is about that window. He takes no picture, reads no passwords and does
  not keep what he read; only his answer stays in the chat. He presses nothing in the window himself. A
  second click on the eye closes it; at first it is closed. Some programs do not tell Windows what is in
  their window; then Cepuk says so.
- **The chat window.** A click on the icon opens a small window beside it, a second click folds it away;
  ⤢ in it opens the large one. The small one needs Edge, Chrome, Brave or Vivaldi.
- **Move it and remove it.** You can drag the icon, and the right mouse button removes it. While another
  program fills the whole screen, a film for example, it hides by itself. Cepuk does not look at your
  screen for this.

## Manuals of your programs

Cepuk can read the manual of a program you use and then answer from it.

- **Ask for it.** Write, for example, “learn the program QGIS”. Cepuk asks for a yes or no, looks for the
  manual on the internet and reads it. A large one takes a long while; you can go on working, he writes in
  the chat when he is done. If the computer restarts, he takes it up again by himself.
- **Give the address.** Not every manual is easy to find. Then send its address: “read the manual of QGIS:
  https://…”. It may be a PDF too. If the PDF is on your side, attach it in the chat and write which
  program it belongs to.
- **He offers it himself.** If you talked with him about a program whose manual he does not know, he asks
  once, later on, whether he should read it. A yes or no is enough.
- **Ask questions.** “How do I save the map as a PDF in QGIS?” He finds the right chapters and answers from
  them. If something is not in the manual, he says so. The language your program speaks fits best.
- **See and forget.** “Which manuals have you read?” and “forget the manual of QGIS”. Each one is kept
  on your computer by itself; your questions are sent nowhere.

## Sharing experience with other homes (Mesh)

One Cepuk can give another one checked experience: what went wrong, what helped, how to check it. Mesh
is off until you turn it on.

1. Tell Cepuk: “Turn Mesh on”.
2. Tell it a case in your own words and ask for a card. You see the whole card, and it leaves only after
   your yes, with the next exchange, once an hour.

The cards lie on the common board mesh.cepuk.de, where everybody can read them. So Cepuk does not send a
card with names, addresses, phone numbers or e-mails. Besides the cards you allowed it tells the board,
under a random number: once a day that your home takes part, and whether somebody else's card helped. No
names and no questions; the network address is visible while connecting, as with every website, and the
board does not write it down.

Cards from others are never run as a program. Cepuk first tries the advice itself and does not use it if
it turns out wrong or dangerous. “How is Mesh doing?” shows what was sent and received and how many homes
take part; “Turn Mesh off” stops it.

**Only among friends.** Instead of the board you can use a private git repository of your own:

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

4. Turn Mesh on and make cards as above. The board is then not used at all.

## The phone app and your other computers

The app is for Android 8 or newer. It is not in the Google store: your own Cepuk gives it out, and it talks to this
Cepuk only.

1. On the computer open the settings of the chat, “Access”, “Cepuk on the phone”, and point the camera of the phone at the code.
2. On the page that opens touch “Download the app”, install it, come back and touch “Connect the app”.

**The helper.** Switch it on in the app; Android asks for the accessibility right. A round sign then stands over other apps:
touch it and say or write what you want. Cepuk reads the screen as text and presses one step at a time. It asks before
it sends, buys or deletes; passwords and codes from messages you type yourself. Speaking needs a service for speech recognition at home, writing always works.

**The screen of a Windows computer.** Settings, “Access”, “Devices and connection”, “Add a computer”. The program shows a code there.
Looking and controlling are two rights: for the second one somebody presses “Allow” at that computer. Its screen always
shows that somebody looks, with “Stop” beside it. Windows of the administrator and the lock screen stay with you.
Two quick touches on the round sign open the map of your devices, three open the chat.

**Updating the app.** In the settings of the app touch “Update the app”. It loads the new version from your Cepuk, asks before the
exchange and keeps the old one: the way back is in the same place. You stay signed in.

**Sending a file.** In the gallery or another app choose “Share”, “Cepuk”. You can put the phone away: the file goes to your computer in pieces and
goes on by itself after a break. When “Cepuk has it” appears, touch the notice: the chat opens with this file and you can ask. For a day you can
also just ask: “What is in the video I sent you?” The files lie on the computer in the folder `projects/agent_core/files/inbox`, sorted by days.
Of a video Cepuk looks at six pictures and hears the first three minutes; for this the computer needs the program ffmpeg and a model that sees pictures.

**As administrator.** Say “open the command prompt as administrator”. Cepuk asks you, then Windows asks on the screen of that computer, where only a
person can press yes. There is no way around it from afar, and that is on purpose.

**From outside.** Set up WireGuard on your router, one connection for each phone, and give the file or the code to the app.
Never open the port of Cepuk to the internet.

**How fast.** With a strong graphics card a step takes a few seconds. A small model on a weak computer needs much
longer and makes more mistakes: begin with short wishes.

## Nothing helps

Tell us on GitHub: https://github.com/Cepuk0/cepuk/issues. If the installation failed, there is a file
`Cepuk-install-report.txt` on your desktop. Your name is taken out of it, but have a look yourself
before you share it.

## Giving it a bigger task: the workshop

Where there is no ready tool, Cepuk writes a program itself, runs it, reads the errors and corrects them. For example:
“work out the sales per month from this file and make an Excel file”, “write a program that names photos by their
date”, “make a stopwatch page for the phone”. Say what should come out, and attach the file if one is needed.

The program runs in a closed place: it sees only copies of the files it needs and has no internet, and your files stay
as they are. It takes minutes, without a graphics card much longer; “Stop” ends the work. You can download the finished
files below the answer, and beside it stands their folder. The first time, Cepuk loads the closed Python from the
internet, 14 MB. Programs with windows and apps for the stores (`.apk`, `.exe`) it does not make yet: you get a page
instead that runs in the browser of phone and computer. Please check important numbers yourself.
