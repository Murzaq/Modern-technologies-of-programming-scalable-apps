"""Build the four defense PDFs from verified runs, with searchable source appendices."""
import hashlib
import json
import textwrap
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

from PIL import Image
from pypdf import PdfReader
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "build/defense"
OUT = ROOT / "reports"
NAMES = ["Клиенты банка", "Депозитные операции", "Кредитные операции", "Эмулятор банкомата"]
SLUGS = ["customers", "deposits", "loans", "atm"]
WIDTH, HEIGHT = A4
LEFT, RIGHT = 41, WIDTH - 41
GREEN, INK, SOFT = "#144941", "#19352F", "#566961"


def fonts():
    mac = Path("/System/Library/Fonts/Supplemental")
    linux = Path("/usr/share/fonts/truetype/dejavu")
    for alias, apple, other in [
        ("Body", "Arial", "DejaVuSans"), ("Bold", "Arial Bold", "DejaVuSans-Bold"),
        ("Title", "Georgia", "DejaVuSerif"), ("Code", "Courier New", "DejaVuSansMono"),
        ("CodeBold", "Courier New Bold", "DejaVuSansMono-Bold")]:
        path = next((p for p in (mac/(apple+".ttf"), linux/(other+".ttf")) if p.exists()), None)
        if path is None:
            raise RuntimeError(f"Install DejaVu fonts for {alias}")
        pdfmetrics.registerFont(TTFont(alias, str(path)))


def amount(number):
    return f"{Decimal(str(number)):,.2f}".replace(",", " ")


class Report:
    def __init__(self, lab):
        self.lab = lab
        self.path = OUT / f"Lab-{lab}-{SLUGS[lab-1]}.pdf"
        self.canvas = Canvas(str(self.path), pagesize=A4, pageCompression=True)
        self.canvas.setTitle(f"Max Bank · {NAMES[lab-1]}")
        self.canvas.setAuthor("Печерский Максим Дмитриевич")
        self.page = 0
        self.expected = {}
        self.new()

    def line(self, x, y, value, font="Body", size=10, color=INK):
        text = str(value)
        assert x + pdfmetrics.stringWidth(text, font, size) <= RIGHT + 1, (self.page, text)
        assert 26 <= y <= HEIGHT - 25, (self.page, y, text)
        self.canvas.setFillColor(HexColor(color))
        self.canvas.setFont(font, size)
        self.canvas.drawString(x, y, text)

    def new(self, subtitle=None):
        if self.page:
            self.canvas.showPage()
        self.page += 1
        self.line(LEFT, HEIGHT-37, "MAX BANK", "Bold", 11, GREEN)
        self.line(LEFT+87, HEIGHT-37, "Лабораторная работа "+str(self.lab), "Body", 10, SOFT)
        self.line(LEFT, 29, "Печерский Максим Дмитриевич   /   Вариант 6   /   Беларусбанк", size=8, color=SOFT)
        self.line(RIGHT-24, 29, str(self.page).rjust(3), "Code", 8, SOFT)
        self.canvas.setStrokeColor(HexColor("#CAD6CB"))
        self.canvas.line(LEFT, HEIGHT-48, RIGHT, HEIGHT-48)
        self.y = HEIGHT-80
        if subtitle:
            self.header(subtitle)

    def header(self, text):
        self.line(LEFT, self.y, text, "Title", 23, GREEN)
        self.y -= 29

    def section(self, text):
        self.y -= 9
        self.line(LEFT, self.y, text, "Bold", 12, GREEN)
        self.y -= 20

    def para(self, text):
        for row in simpleSplit(text, "Body", 10.5, RIGHT-LEFT-3):
            self.line(LEFT, self.y, row, size=10.5)
            self.y -= 15
        self.y -= 7

    def table(self, headers, rows, widths):
        assert sum(widths) <= RIGHT-LEFT
        for i, row in enumerate([headers, *rows]):
            if i == 0 or i % 2:
                self.canvas.setFillColor(HexColor("#DBE7DC" if i == 0 else "#F3F6F1"))
                self.canvas.rect(LEFT, self.y-5, sum(widths), 19, stroke=0, fill=1)
            x = LEFT+5
            for value, width in zip(row, widths, strict=True):
                value = str(value)
                font = "Bold" if i == 0 else "Body"
                size = min(9, (width-9)*9/max(pdfmetrics.stringWidth(value, font, 9), 1))
                assert size >= 6.5, value
                self.line(x, self.y, value, font, size)
                x += width
            self.y -= 19
        self.y -= 8

    def source_link(self, label, url):
        self.line(LEFT, self.y, label, "Bold", 9, GREEN)
        width = pdfmetrics.stringWidth(label, "Bold", 9)
        self.canvas.linkURL(url, (LEFT, self.y-2, LEFT+width, self.y+10), relative=0)
        self.y -= 16

    def screenshot(self, path, max_height=255):
        with Image.open(path) as source:
            width, height = source.size
            scale = min((RIGHT-LEFT)/width, max_height/height)
            self.canvas.drawImage(ImageReader(source), LEFT, self.y-height*scale, width*scale, height*scale)
            self.y -= height*scale + 13

    def listing(self, lines, font="Code", size=7.6):
        max_chars = int((RIGHT-LEFT)/pdfmetrics.stringWidth("M", font, size))
        for line in lines:
            raw = line.expandtabs(4)
            for i in range(0, max(1,len(raw)), max_chars):
                chunk = raw[i:i+max_chars]
                if self.y < 53:
                    self.new()
                self.line(LEFT, self.y, chunk, font, size)
                if chunk.strip():
                    self.expected.setdefault(self.page, []).append(chunk.strip())
                self.y -= size+2.6

    def app_source(self):
        files = sorted(f for f in (ROOT/"src").rglob("*") if f.is_file())
        if self.lab == 1:
            selected = {"Customers.java", "customers.js", "schema.sql", "BankTest.java"}
            files = [f for f in files if f.name in selected]
        else:
            files += [ROOT/"settings.gradle", ROOT/"build.gradle", ROOT/"gradle/wrapper/gradle-wrapper.properties",
                      ROOT/"gradlew", ROOT/"gradlew.bat", *sorted((ROOT/"scripts").glob("*.py")), ROOT/"scripts/requirements.txt"]
        self.new("Приложение. Исходный код")
        self.para("Код напечатан в порядке файлов. Длинные строки перенесены по ширине страницы. "
                  "После имени файла указан префикс SHA-256 исходных байтов.")
        for path in files:
            if self.y < 120:
                self.new()
            self.y -= 9
            self.line(LEFT, self.y, str(path.relative_to(ROOT)), "Bold", 9, GREEN)
            self.y -= 13
            digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
            self.line(LEFT, self.y, "SHA-256  "+digest, "Code", 7.6, SOFT)
            self.y -= 15
            self.listing(path.read_text().splitlines())

    def finish(self):
        self.canvas.save()
        # Verify that every printed source line is searchable on its intended page.
        doc = PdfReader(self.path)
        assert len(doc.pages) == self.page
        for page, chunks in self.expected.items():
            text = doc.pages[page-1].extract_text()
            for chunk in chunks:
                assert chunk in text, (self.path.name, page, chunk)
        print(f"{self.path.name}: {self.page} pages, searchable source verified")


def accounts(r, data):
    rows = [[a["num"], a["code"], amount(a["debit"]), amount(a["credit"]), amount(a["balance"])]
            for a in data["accounts"]]
    r.table(["Номер счёта","Код","Дебет, BYN","Кредит, BYN","Сальдо, BYN"], rows, [99,40,120,120,124])


def customers(r, data):
    r.para("Веб-клиент создаёт, меняет и удаляет карточки клиентов. Список отсортирован по фамилии. "
           "Spring проверяет запрос до записи в H2. Для паспорта и личного номера действуют отдельные ограничения уникальности.")
    r.para("Вариант 6 включает пол и признак воинской обязанности. Город, семейное положение, гражданство и инвалидность берутся из справочников. "
           "Запись студента содержит его ФИО. Даты, номера документов, адреса и телефоны в примере учебные.")
    r.section("Результат проверки")
    r.table(["Сценарий","Результат"], [
        ["Пять клиентов, в том числе Печерский М. Д.","Карточки видны в списке"],
        ["Только обязательные поля","Запись сохранена"],
        ["Дубликат, повтор паспорта или личного номера","Запрос отклонён"],
        ["Пропуск каждого обязательного поля","Ошибка возле поля"],
        ["Числовая фамилия, пробел, неверная дата или маска","Запись в H2 не добавлена"],
        ["Правка адреса и удаление тестовой записи","Остались пять клиентов"]], [305,198])
    r.screenshot(EVIDENCE/"deposit/customers.png")
    r.new("Проверка полей в двух слоях")
    r.para("WebDriver заполнил поля в Chrome и проверил ошибки в форме. Отдельный тест отправил те же типы запросов прямо в REST API. "
           "До и после каждого отказа он сравнил строки таблицы customer через JDBC.")
    r.section("Клиент • customers.js")
    js = (ROOT/"src/main/resources/static/customers.js").read_text().splitlines()
    start = next(i for i,v in enumerate(js) if 'if (!value && !optional.has(key))' in v)
    r.listing(js[start:start+3], "CodeBold", 8.6)
    r.section("Сервер • Customers.java")
    java = (ROOT/"src/main/java/bank/Customers.java").read_text().splitlines()
    start = next(i for i,v in enumerate(java) if 'if (value.isEmpty())' in v)
    end = next(i for i,v in enumerate(java) if 'if (pattern != null' in v)
    r.listing(java[start:end+1], "CodeBold", 8.3)
    r.section("Как повторить")
    r.listing(["./gradlew test", ".venv/bin/python scripts/defense.py deposit"], size=9)
    r.para(f"В протоколе браузера записано {len(data['customerChecks'])} проверок. Скрипт сохраняет снимок списка и файл evidence.json в build/defense/deposit.")


def deposits(r, data):
    r.para("Два вклада клиента Печерского М. Д. открыты на 3 месяца по 3 650 BYN. У каждого договора есть отдельные счета основной суммы и процентов. "
           "Касса принимает взнос, затем банк зачисляет средства в фонд. Начальный капитал фонда составляет 1 000 000 BYN.")
    r.section("Счета после открытия двух вкладов")
    accounts(r, data["six"])
    r.para("1010 — касса, 7327 — фонд. Коды 3404 и 3414 относятся к основной сумме, 3470 и 3471 — к процентам. "
           "Нулевое сальдо на счёте основной суммы после открытия отражает перевод вклада в фонд.")
    r.section("Проверка расчёта")
    r.para("За день вклад до востребования приносит 3 650 × 0,005 / 365 = 0,05 BYN. Срочный вклад приносит 3 650 × 0,065 / 365 = 0,65 BYN. "
           "За 90 дней банк выплатил 4,50 и 58,50 BYN.")
    r.table(["Дата","Событие","Выплата процентов, BYN"], [
        ["01.02.2026","Первый месяц до востребования","1,55"],
        ["01.02.2026","Срочный вклад, начислено 20,15","0,00"],
        ["01.04.2026","Срочный вклад, конец срока","58,50"]], [86,251,166])
    r.para("В день погашения касса вернула по 3 650 BYN. Конечный остаток фонда и кассы составил 999 937,00 BYN. "
           "Повтор закрытия на ту же дату сохранил каждую строку журнала и все остатки.")
    r.section("Условия Беларусбанка")
    r.para("Для BYN выбраны ставка до востребования 0,50% и ставка трёхмесячного вклада «Правильный выбор» 6,50%. "
           "У банка по срочному вкладу проценты капитализируются каждый месяц. По заданию банк выдаёт их в конце срока.")
    r.source_link("Ставка вклада до востребования", "https://belarusbank.by/fizicheskim_licam/vklady/informatsiya_o_razmere_stavki/")
    r.source_link("«Правильный выбор»", "https://belarusbank.by/fizicheskim_licam/vklady/pravilnyy-vybor-bezotzyvnyy/")
    r.section("Как повторить")
    r.listing(["python3 scripts/services.py deposit", ".venv/bin/python scripts/defense.py deposit"], size=9)


def loans(r, data):
    r.para("Два вклада и два кредита открыты на имя одного клиента. Для этой работы начальный капитал фонда составляет 100 000 000 000 BYN. "
           "Банк выдал по 1 200 BYN на три месяца. Оба договора получили счета основной суммы и процентов.")
    r.section("Счета при четырёх действующих договорах")
    accounts(r, data["ten"])
    r.para("Для L-ANN сумма доступна по карте. Кредитовое сальдо счёта 2400 показывает средства к выдаче. "
           "Для L-END клиент получил всю сумму в кассе при подписании. Остаток долга по каждому договору виден в графике платежей.")
    r.section("Закрытие дня")
    r.para("Банк одной транзакцией проводит платежи за период и продвигает банковскую дату. "
           "Блокировка строки даты упорядочивает кассовые операции и закрытие дня. "
           "Тест отправил два параллельных запроса на одну дату и нашёл в H2 ровно одно начисление.")
    r.new("Графики платежей")
    r.para("Даты платежей следуют за датой выдачи с шагом в месяц. Ставка за период равна годовой ставке, делённой на 12. "
           "Банк округляет сумму до копеек и закрывает остаток последним платежом.")
    for ref, title in [("L-ANN","Аннуитет • 12% годовых"),("L-END","Проценты каждый месяц • 18% годовых")]:
        r.section(title)
        rows=[[str(p["due"])]+[amount(p[k]) for k in ("opening","interest","principal","payment","remaining")] for p in data["schedules"][ref]]
        r.table(["Дата","Долг до","Проценты","Основной долг","Платёж","Остаток"], rows, [76,85,80,92,80,90])
    r.para("Проверка вручную для аннуитета даёт платёж 1 200 × 0,01 / (1 - 1,01^(-3)) = 408,03 BYN. "
           "Для второго кредита проценты за месяц составляют 1 200 × 0,015 = 18 BYN. На 1 апреля оба долга погашены. "
           "После расчётов по четырём договорам остаток фонда составил 100 000 000 015,08 BYN.")
    r.section("Программы банка и условия задания")
    r.para("За основу взяты потребительский кредит и овердрафт «ПраЗапас». Ставки 12% и 18%, графики платежей и срок три месяца заданы для лабораторной работы.")
    r.source_link("Потребительский кредит Беларусбанка", "https://belarusbank.by/fizicheskim_licam/kredit/consumer/kredit-1/")
    r.source_link("Овердрафт «ПраЗапас»", "https://belarusbank.by/fizicheskim_licam/kredit/consumer/overdraftnyy-kredit-prazapas/")
    r.section("Как повторить")
    r.listing(["python3 scripts/services.py combined", ".venv/bin/python scripts/defense.py combined"], size=9)


def atm(r, data):
    trace=data["atm"]
    entry, a=trace["journal"], trace["account"]
    r.para("Карта привязана к договору L-ANN. Сервер проверяет PIN, определяет счёт по карте и принимает одну операцию после каждой проверки. "
           "Клиент запоминает номер карты до её возврата. Три ошибки PIN подряд завершают сеанс.")
    r.section("Снятие наличных")
    r.table(["Параметр","Значение"], [
        ["Счёт договора L-ANN", a["num"]], ["Доступно до снятия","1 200,00 BYN"],
        ["Выдано через банкомат",amount(entry["amount"])+" BYN"], ["Доступно после снятия",amount(a["available"])+" BYN"],
        ["Проводка № "+str(entry["id"]), "Дт "+entry["dr"]+"   Кт "+entry["cr"]]], [205,298])
    r.para("Следующий запрос баланса вернул ту же сумму, что журнал счёта. Попытка снять 2 000 BYN завершилась отказом. "
           "Снимки журнала и счетов до и после отказа совпали.")
    r.screenshot(EVIDENCE/"combined/atm-withdrawal.png", 265)
    r.section("Проверки в браузере")
    r.para("Chrome прошёл вход по карте, повторный ввод PIN, запрос остатка, снятие, возврат карты и печать чека через диалог браузера. "
           "Отрицательная сумма, дробь и буквы вызвали ошибку в форме.")
    r.listing([".venv/bin/python scripts/defense.py combined"], size=9)


def main():
    fonts()
    OUT.mkdir(exist_ok=True)
    tests=ET.parse(ROOT/"build/test-results/test/TEST-bank.BankTest.xml").getroot()
    assert int(tests.attrib["tests"]) >= 3 and all(int(tests.attrib[k])==0 for k in ("failures","errors","skipped"))
    data = {k:json.loads((EVIDENCE/k/"evidence.json").read_text()) for k in ("deposit","combined")}
    for lab, describe in enumerate((customers,deposits,loans,atm),1):
        r=Report(lab)
        r.header(NAMES[lab-1])
        r.para("Печерский Максим Дмитриевич   ·   Вариант 6   ·   ОАО «АСБ Беларусбанк»")
        describe(r, data["deposit" if lab<=2 else "combined"])
        r.app_source()
        r.finish()


if __name__ == "__main__":
    main()
