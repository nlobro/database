"""Генерирует ER-диаграмму и схему потоков данных в PNG."""
import math
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FONTS = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
INK = "#14273b"
MUTED = "#4a6072"
BG = "#f3f7f9"
EDGE = "#4d7183"
PALETTE = {"staging": ("#194c5f", "#f3fbfd"), "core": ("#234870", "#ffffff"),
           "ops": ("#674168", "#fcf6fb"), "analysis": ("#166256", "#f2fbf6")}


def font(size, bold=False):
    return ImageFont.truetype(str(FONTS / ("arialbd.ttf" if bold else "arial.ttf")), size)


def text(draw, xy, value, size, bold=False, color=INK):
    draw.text(xy, value, font=font(size, bold), fill=color)


def arrow(draw, points, color=EDGE, dashed=False):
    if dashed:
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            length = math.hypot(x2 - x1, y2 - y1)
            for start in range(0, int(length), 17):
                end = min(start + 9, length)
                segment = [(x1 + (x2 - x1) * t / length, y1 + (y2 - y1) * t / length)
                           for t in (start, end)]
                draw.line(segment, fill=color, width=4)
    else:
        draw.line(points, fill=color, width=4, joint="curve")
    (previous_x, previous_y), (x, y) = points[-2:]
    angle = math.atan2(y - previous_y, x - previous_x)
    ends = [(x - 16 * math.cos(angle + offset), y - 16 * math.sin(angle + offset))
            for offset in (-0.48, 0.48)]
    draw.polygon([(x, y), *ends], fill=color)


def node(draw, x, y, width, title, lines, group="core", height=None):
    header, fill = PALETTE[group]
    height = height or 68 + 33 * len(lines)
    draw.rounded_rectangle((x, y, x + width, y + height), radius=17, fill=fill,
                           outline="#c6d5df", width=2)
    draw.rounded_rectangle((x, y, x + width, y + 49), radius=16, fill=header)
    draw.rectangle((x, y + 25, x + width, y + 49), fill=header)
    text(draw, (x + 20, y + 11), title, 27, True, "#ffffff")
    for index, line in enumerate(lines):
        text(draw, (x + 20, y + 61 + 33 * index), line, 22)
    return height


def canvas(title, subtitle, height):
    image = Image.new("RGB", (1900, height), BG)
    draw = ImageDraw.Draw(image)
    text(draw, (58, 29), title, 47, True)
    text(draw, (60, 89), subtitle, 27, color=MUTED)
    return image, draw


def er_diagram():
    image, draw = canvas("ER-диаграмма интернет-магазина",
                         "PostgreSQL • 10 таблиц • стрелка направлена от родителя к дочерней таблице",
                         1220)
    relationships = [
        ([(497, 212), (710, 212)], False),
        ([(497, 251), (553, 251), (553, 463), (710, 463)], False),
        ([(497, 479), (710, 479)], False),
        ([(497, 730), (620, 730), (620, 546), (710, 546)], False),
        ([(1140, 307), (1280, 307), (1280, 660), (1080, 660), (1080, 690)], True),
        ([(907, 628), (907, 690)], False),
        ([(1140, 507), (1380, 507)], False),
        ([(1380, 758), (1140, 758)], False),
        ([(1380, 997), (1270, 997), (1270, 916), (1140, 916)], False),
    ]
    for path, optional in relationships:
        arrow(draw, path, dashed=optional)
    node(draw, 67, 155, 430, "etl.load_batch",
         ["PK batch_id", "UQ content_sha256", "Время и метрики загрузки"], "staging")
    node(draw, 710, 155, 430, "etl.raw_line",
         ["PK raw_id", "FK batch_id  •  лист и строка", "8 исходных полей XLSX",
          "UQ (batch_id, raw_id)"], "staging")
    node(draw, 67, 412, 430, "shop.country",
         ["PK country_id", "UQ name"])
    node(draw, 67, 663, 430, "shop.customer",
         ["PK customer_id", "UQ source_customer_id"])
    node(draw, 710, 407, 430, "shop.sale_document",
         ["PK document_id", "FK batch_id, country_id, customer_id",
          "Номер и время счёта", "UQ бизнес-ключ документа"], height=221)
    node(draw, 710, 690, 430, "shop.sale_line",
         ["PK line_id", "FK (batch_id, document_id)", "FK (batch_id, raw_id), UQ raw_id",
          "FK product_id, kind", "quantity, unit_price"], height=256)
    node(draw, 1380, 407, 430, "shop.payment",
         ["PK payment_id, FK document_id", "UQ reference", "Сумма, статус, время"], "ops")
    node(draw, 1380, 681, 430, "shop.product",
         ["PK product_id, UQ stock_code", "title, is_merchandise"])
    node(draw, 1380, 933, 430, "shop.line_kind",
         ["PK code", "description"])
    node(draw, 67, 909, 430, "shop.audit_log",
         ["PK event_id", "Роль, время, операция, JSONB", "Аудит покупателя и оплаты"], "ops")
    text(draw, (67, 1110), "Связи 1:N. Исходная строка → позиция: 1:0..1 (пунктир). Аудит хранит снимки без FK.", 26)
    text(draw, (67, 1153), "PK — первичный ключ · FK — внешний ключ · UQ — уникальность · Покупатель у счёта необязателен", 24, color=MUTED)
    destination = ROOT / "docs" / "diagrams" / "er_diagram.png"
    destination.parent.mkdir(parents=True, exist_ok=True)
    image.save(destination)


def data_flow():
    image, draw = canvas("Потоки данных интернет-магазина",
                         "Источник → версия загрузки → нормализованная модель → аналитика и обслуживание",
                         785)
    connections = [
        [(445, 236), (515, 236)], [(895, 236), (965, 236)], [(1355, 236), (1425, 236)],
        [(1155, 328), (1155, 379), (705, 379), (705, 457)],
        [(1615, 351), (1615, 420), (273, 420), (273, 457)],
        [(1515, 351), (1515, 398), (1122, 398), (1122, 457)],
        [(1695, 351), (1695, 457)],
        [(1330, 570), (1441, 570)],
    ]
    for connection in connections:
        arrow(draw, connection)
    node(draw, 65, 161, 380, "UCI Online Retail II",
         ["Два листа XLSX", "Исторические позиции", "Лицензия CC BY 4.0"], "staging")
    node(draw, 515, 161, 380, "Пакетный COPY",
         ["SHA-256 книги и версия", "etl.load_batch", "etl.raw_line"], "staging")
    node(draw, 965, 161, 390, "Проверки и очистка",
         ["Поля, цены, даты, количество", "Точные повторы и виды строк", "Одна транзакция ETL"], "staging")
    node(draw, 1425, 161, 395, "Рабочие таблицы",
         ["Счёт и его позиции", "Товары, страны, покупатели", "Виды строк и связи по FK"], "core", height=190)
    node(draw, 65, 457, 416, "Витрины и выгрузка",
         ["Оборот по странам и месяцам", "Активность и риск покупателя",
          "REFRESH → pandas → CSV", "Доступ аналитика к агрегатам"], "analysis", height=206)
    node(draw, 515, 457, 380, "Отчёт о качестве",
         ["Сверка XLSX и PostgreSQL", "Дубли и исключения", "Остаются в etl.raw_line"], "staging")
    node(draw, 965, 457, 365, "Модельные оплаты",
         ["Менеджер: транзакция", "Успех или полный откат", "Поддержка: статус счёта"], "ops", height=206)
    node(draw, 1441, 457, 379, "Аудит и контроль",
         ["Аудит клиентов и оплат", "Триггеры и права ролей", "Просмотр у администратора"], "ops", height=206)
    text(draw, (65, 719), "Порог публикации в витрине продаж: 10 счетов с продажей в группе «страна × месяц».",
         25, color=MUTED)
    destination = ROOT / "docs" / "analysis" / "data_flow.png"
    image.save(destination)


if __name__ == "__main__":
    er_diagram()
    data_flow()
