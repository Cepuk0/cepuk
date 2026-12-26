# Taking part

Thank you for helping Cepuk grow. Questions, ideas and mistakes are welcome as an
[issue on GitHub](https://github.com/Cepuk0/cepuk/issues).

## Principles you will meet in the code

1. **The model understands, the code carries out.** No walls of keywords in front of the model.
2. **Unsure? Ask like a person.** One precise question, never “unknown command”.
3. **Only say what is true.** “Done” is said by the program that did it, not by the model.
4. **Whatever could destroy something waits for a yes** to exactly that action. So do money, the
   physical world and anything that leaves the house.
5. **Reality decides.** A disagreement is settled by a test or a measurement, not by who sounds more
   confident.

## Before you open a pull request

- Say *why* the change is needed, what you tried, and how you checked it.
- Try it in a real chat with a small model too (`qwen3.5:4b-q4_K_M`), in more than one language and with
  words nobody has thought of before.
- Run `python tools/privacy_scan.py FILE…` over what you changed. Names, addresses, domains and
  device ids of real people have no place in the repository, not in tests or screenshots either.
- The test suite of the author's home names a real family and is therefore not published yet; your
  change is run through it before it is taken in.

By contributing you agree that your contribution is licensed under the Apache License 2.0.
