# Sprocket Printer

A small Windows app that prints photos on an HP Sprocket over Bluetooth, without HP's app.

![The app window with a test picture loaded](docs/screenshot.png)

## The problem it solves

HP's own app kept sending the same picture to my Sprocket several times, wasting photo paper. HP doesn't support printing to a Sprocket from Windows either.

The printer itself was fine, so this app replaces the software. It is built to avoid duplicate prints:

- One click sends the photo once. Further clicks are ignored while it is sending.
- It never retries on its own.
- It asks before sending the same photo again.
- If the connection drops when the photo may already have arrived, it tells you to check the printer first.

You can also rotate a photo, and either fill the paper or keep the whole picture with white borders.

## Will it work with my Sprocket?

It needs a Sprocket that accepts files through **Bluetooth Object Push**, the standard way to send a file over Bluetooth.

It has been tested with one printer: a 2x3 inch Sprocket that Windows shows as `HP sprocket (xx:xx)` over Bluetooth, and as USB device `0572:5100`. The first two pictures sent to it printed once each, with no repeats. Other models are untested, and some, reportedly including the Sprocket 200, use a different protocol and probably won't work.

To check yours, pair it and run this in PowerShell:

```powershell
Get-PnpDevice -PresentOnly | Where-Object InstanceId -like 'BTHENUM\{00001105*'
```

If an Object Push entry appears for the Sprocket, it is worth trying. Other paired devices, such as phones, can also be listed.

## Install

You need Windows with Bluetooth, and [Python](https://www.python.org/downloads/) 3.9 or newer.

1. Download this repository and open a terminal in its folder.
2. Install the one dependency, Pillow:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Turn the Sprocket on and pair it in **Settings > Bluetooth & devices > Add device > Bluetooth**.

## Use

```powershell
python sprocket_app.pyw
```

Choose a photo, check the preview, and click **Print one copy**. The app finds the paired Sprocket by its name. If more than one is paired, it asks which to use.

You can also call it from Python:

```python
from PIL import Image
import sprocket

name, address = sprocket.find_printers()[0]
photo = sprocket.prepare(Image.open("photo.jpg"))
sprocket.print_image(address, photo)
```

## Troubleshooting

| What you see | What to try |
|---|---|
| "No paired Sprocket found" | Pair the printer in Windows Settings, then press Print again. |
| "Not printed" | The Sprocket switches itself off when idle. Turn it on and press Print again. |
| "The photo may have been sent" | Wait and check the printer before printing again. |
| The printer doesn't respond | Turn off Bluetooth on any phone that uses the Sprocket, since it may be holding the connection. |
| Fine lines across the print | On the test printer these also appeared with HP's app, so they came from the printer. Try the calibration sheet from the paper pack, placed at the bottom with its barcode down. |

The USB cable is only useful for charging here. The app prints over Bluetooth.

## How it works

`sprocket.py` turns the photo into a 640x960 JPEG and sends it with OBEX Object Push over a Bluetooth RFCOMM connection. `sprocket_app.pyw` is the window.

"Accepted" means the printer received the whole file. The app can't see whether the paper came out correctly.

## Tests

The tests use a simulated printer, so they need no Sprocket and no paper. The second one briefly opens the app window.

```powershell
python tests/test_sprocket.py
python tests/test_app.py
```

## Status

Shared as is, with no further development planned.

This is an independent project. It is not made, endorsed or supported by HP. HP and Sprocket are trademarks of their owners.

## License

[MIT](LICENSE)
