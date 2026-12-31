# Components of others

## Inside this folder

| Component | Where | Licence |
| --- | --- | --- |
| Quicksand font | `web/brand/Quicksand.ttf` | SIL Open Font License 1.1 (`web/brand/OFL-Quicksand.txt`) |
| [WireGuard tunnel library](https://git.zx2c4.com/wireguard-android) 1.0.20260102, unchanged | inside the phone app `web/phone/cepuk.apk` | Apache-2.0; its part in Go (wireguard-go): MIT |
| [ZXing core](https://github.com/zxing/zxing) 3.5.3, unchanged | inside the phone app `web/phone/cepuk.apk` | Apache-2.0 |

The source of the phone app lies in `phone_app/`. "WireGuard" is a registered trademark of Jason A. Donenfeld.

## Downloaded by the installer

Each comes from its own publisher and keeps its own licence.

| Component | What for | Licence |
| --- | --- | --- |
| [uv](https://github.com/astral-sh/uv) | fetches Python; used during the installation only | Apache-2.0 or MIT |
| [Python](https://www.python.org) ([standalone build](https://github.com/astral-sh/python-build-standalone)) | runs Cepuk | PSF License |
| [Ollama](https://ollama.com) | runs the language model | MIT |
| [Qwen3 and Qwen3.5](https://huggingface.co/Qwen) by Alibaba Cloud | the language model | Apache-2.0 |

Python libraries, exact versions in `requirements.txt`:

| Library | Licence |
| --- | --- |
| uvicorn, starlette, httpx, pypdf | BSD-3-Clause |
| fastapi, pydantic, PyYAML, python-docx, openpyxl | MIT |
| requests, python-multipart, tzdata | Apache-2.0 |
| cryptography | Apache-2.0 or BSD-3-Clause |
| pillow | MIT-CMU |
| certifi | MPL-2.0 |
| fpdf2 | LGPL-3.0 |

They bring a few libraries of their own; `pip show NAME` names the licence of each.

## Services on the internet

| Service | What for | Terms |
| --- | --- | --- |
| [Open-Meteo](https://open-meteo.com/) | weather forecast, finding a town by its name ([GeoNames](https://www.geonames.org/)) | data CC BY 4.0; the free service is for non-commercial use |
