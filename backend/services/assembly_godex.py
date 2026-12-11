"""Direct EZPL printing to the GoDEX configured for the assembly terminal."""

import io
import ipaddress
import os
import socket

from PIL import Image, ImageOps

from label_generator import generate_thermal_label_png


def printer_address(value: str) -> str | None:
    try:
        address = ipaddress.IPv4Address(value.strip())
    except ipaddress.AddressValueError:
        return None
    networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    return str(address) if any(address in ipaddress.IPv4Network(network) for network in networks) else None


def configured_printer(saved_address: str | None) -> str | None:
    value = os.getenv("ASSEMBLY_GODEX_IP", "") if saved_address is None else saved_address
    return printer_address(value)


def build_job(pages: list[dict], orientation: str) -> bytes:
    width, height = (80, 100) if orientation == "vertical" else (100, 80)
    setup = f"^Q{height},3\r\n^W{width}\r\n^H10\r\n^P1\r\n^S4\r\n^C1\r\n^R0\r\n~Q+0\r\n".encode("ascii")
    blocks = [setup]
    for fields in pages:
        with Image.open(io.BytesIO(generate_thermal_label_png(fields, orientation))) as image:
            dots = ImageOps.invert(image)
            blocks.extend((
                f"^L\r\nQ0,0,{dots.width // 8},{dots.height}\r\n".encode("ascii"),
                dots.tobytes(),
                b"\r\nE\r\n",
            ))
    return b"".join(blocks)


class PrinterError(RuntimeError):
    pass


def send_job(address: str, job: bytes) -> None:
    try:
        with socket.create_connection((address, 9100), timeout=2) as connection:
            connection.sendall(b"~S,STATUS\r\n")
            status = connection.recv(64).decode("ascii", errors="replace").strip().split(",", 1)[0]
    except OSError as error:
        raise PrinterError("GoDEX недоступен. Проверьте питание и подключение принтера к сети.") from error
    if status not in {"00", "09"}:
        detail = {
            "01": "Замялась этикетка", "02": "Закончились этикетки", "03": "Закончился риббон",
            "04": "Открыта крышка", "05": "Принтер на паузе",
        }.get(status, "Проверьте состояние принтера")
        raise PrinterError(f"GoDEX не готов к печати. {detail}.")
    try:
        with socket.create_connection((address, 9100), timeout=3) as connection:
            connection.sendall(job)
    except OSError as error:
        raise PrinterError("Отправка на GoDEX прервалась. Проверьте, какие этикетки вышли, перед повтором.") from error
