"""Read the supplied Office workbook directly and build a distributor stock ledger."""
import collections
import datetime as dt
import json
import math
import posixpath
import re
import sqlite3
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent.parent
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def read_workbook(path):
    with ZipFile(path) as book:
        strings = [''.join(t.text or '' for t in x.iterfind('.//{*}t'))
                   for x in ET.fromstring(book.read('xl/sharedStrings.xml'))]
        rel = {r.get('Id'): r.get('Target') for r in ET.fromstring(book.read('xl/_rels/workbook.xml.rels'))}
        result = {}
        for sheet in ET.fromstring(book.read('xl/workbook.xml')).findall('.//{*}sheet'):
            rid = next(v for k, v in sheet.attrib.items() if k.endswith('}id'))
            target = rel[rid]
            path = target.lstrip('/') if target.startswith('/') else posixpath.join('xl', target)
            rows = []
            for row in ET.fromstring(book.read(path)).findall('.//{*}row'):
                values = {}
                for c in row.findall('{*}c'):
                    col = re.match('[A-Z]+', c.get('r'))[0]
                    value = c.findtext('{*}v', '')
                    if c.get('t') == 's':
                        value = strings[int(value)]
                    elif c.get('t') == 'inlineStr':
                        value = ''.join(t.text or '' for t in c.iterfind('.//{*}t'))
                    values[col] = value
                rows.append(values)
            result[sheet.get('name')] = [
                {key: r.get(col, '') for col, key in rows[0].items() if key} for r in rows[1:]
            ]
    return result


class Catalog:
    def __init__(self, path=ROOT / 'Marico_Synthetic_Data.xlsx'):
        sheets = read_workbook(path)
        prefs = {r['Retailer_ID']: r for r in sheets['Retailer_Preferences']}
        self.retailers = {r['Retailer_ID']: {**r, **prefs[r['Retailer_ID']]} for r in sheets['Retailer_Master']}
        self.products = {p['SKU_ID']: p for p in sheets['Product_Master']}
        self.history = collections.defaultdict(dict)
        for h in sheets['Purchase_History']:
            self.history[h['Retailer_ID']][h['SKU_ID']] = h
        self.inventory = sheets['Distributor_Inventory']
        self.snapshot = max(x['Last_Updated'] for x in self.inventory)
        self.scenarios = sheets['Call_Scenarios']

    def due(self, rid):
        freq = int(self.retailers[rid]['Purchase_Frequency_Days'])
        return max((int(h['Days_Since_Last_Order']) - freq for h in self.history[rid].values()), default=0)

    def offers(self, db, rid, cart=None):
        r = self.retailers[rid]
        stocks = dict(db.execute('SELECT sku,units FROM stock WHERE distributor=?', (r['Distributor_ID'],)))
        ranked = []
        for sku, h in self.history[rid].items():
            p = self.products[sku]
            if stocks.get(sku, 0) < int(p['MOQ_Units']):
                continue
            days = int(h['Days_Since_Last_Order'])
            freq = int(r['Purchase_Frequency_Days'])
            qty = math.ceil((int(h['Last_Order_Quantity_Units']) + int(h['Average_Monthly_Quantity_Units']) * freq / 30) / 2)
            qty = min(stocks[sku], max(int(p['MOQ_Units']), qty))
            ranked.append(dict(sku=sku, name=label(p), qty=qty, last=int(h['Last_Order_Quantity_Units']),
                               days=days, stock=stocks[sku], score=round(days/freq + 0.25*(p['Brand'] in r['Preferred_Brands']), 3)))
        ranked.sort(key=lambda x: (-x['score'], x['sku']))
        if not cart:
            return ranked
        brands = {self.products[k]['Brand'] for k in cart}
        hint = r['Cross_Sell_Opportunity'].lower()
        def relevance(sku):
            p = self.products[sku]
            if sku in cart or stocks.get(sku, 0) < int(p['MOQ_Units']):
                return 0
            if 'trade-up' in hint and 'P002' in cart and sku == 'P001':
                # Only when stock covers at least the same volume: a trade-up must never shrink the order.
                needed = math.ceil(cart['P002'] * size_ml(self.products['P002']) / size_ml(self.products['P001']))
                return 4 if stocks.get('P001', 0) >= needed else 0
            if p['Brand'] not in brands and any(x in hint and x in label(p).lower() for x in ('saffola oats','saffola gold','livon','set wet')):
                return 3
            if p['Brand'] not in brands and sku in self.history[rid]:
                return 2
            return 0
        candidates = sorted(self.products, key=lambda k: (-relevance(k), -next((x['score'] for x in ranked if x['sku']==k),0), k))
        for sku in candidates:
            value = relevance(sku)
            if value:
                entry = next((x for x in ranked if x['sku']==sku), dict(sku=sku,name=label(self.products[sku]),qty=int(self.products[sku]['MOQ_Units'])))
                if value == 4:
                    # A trade-up replaces the 200 ml line, so offer at least the same volume in 500 ml packs.
                    litres = cart['P002'] * size_ml(self.products['P002'])
                    entry = {**entry, 'qty': math.ceil(litres / size_ml(self.products['P001']))}
                return [{**entry, 'basis': 'history' if sku in self.history[rid] else 'preference', 'trade_up':value==4}]
        return []


def label(product):
    return product['Product_Name'] + ' ' + product['Pack_Size']


def size_ml(product):
    """Pack size in ml or g (litres and kg converted)."""
    amount, unit = product['Pack_Size'].split()
    return float(amount) * (1000 if unit in ('litre', 'kg') else 1)


def connect(path):
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    return db


def initialize(path, cat):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as db:
        db.executescript("""
          PRAGMA journal_mode=WAL;
          CREATE TABLE IF NOT EXISTS stock(distributor TEXT, sku TEXT, units INTEGER CHECK(units>=0), PRIMARY KEY(distributor,sku));
          CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY, retailer TEXT, data TEXT);
          CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, call_id TEXT UNIQUE, data TEXT);
          CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, call_id TEXT, kind TEXT, note TEXT, created TEXT);
          CREATE TABLE IF NOT EXISTS suppressed(retailer TEXT PRIMARY KEY);
          CREATE TABLE IF NOT EXISTS requests(call_id TEXT, token TEXT, result TEXT, PRIMARY KEY(call_id,token));
        """)
        db.executemany('INSERT OR IGNORE INTO stock VALUES(?,?,?)', [
            (r['Distributor_ID'], r['SKU_ID'], int(r['Available_Stock_Units'])) for r in cat.inventory])


def now():
    return dt.datetime.now(IST).isoformat(timespec='seconds')


def pack_json(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'))
