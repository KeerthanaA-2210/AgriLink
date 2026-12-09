import os
import sqlite3
from functools import wraps

import requests
from flask import Flask, request, redirect, session, flash, render_template_string
from jinja2 import DictLoader
from werkzeug.security import generate_password_hash, check_password_hash

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, 'agrilink.db')
app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'local-demo-secret-change-before-deployment')
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=os.getenv('COOKIE_SECURE', '0') == '1')


def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


def run(sql, args=(), fetch=False):
    c = conn()
    try:
        cur = c.execute(sql, args)
        result = cur.fetchall() if fetch else cur.lastrowid
        c.commit()
        return result
    finally:
        c.close()


def table_columns(c, table):
    return {row['name'] for row in c.execute(f'PRAGMA table_info({table})').fetchall()}


def add_column_if_missing(c, table, column, definition):
    if column not in table_columns(c, table):
        c.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')


def init():
    c = conn()
    c.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL, role TEXT NOT NULL, phone TEXT DEFAULT '',
            location TEXT DEFAULT '', status TEXT DEFAULT 'pending'
        );
        CREATE TABLE IF NOT EXISTS listings (
            id INTEGER PRIMARY KEY, farmer_id INTEGER NOT NULL, crop TEXT NOT NULL,
            quantity REAL NOT NULL, quality TEXT DEFAULT '', location TEXT DEFAULT '',
            price REAL NOT NULL, description TEXT DEFAULT '', status TEXT DEFAULT 'active'
        );
        CREATE TABLE IF NOT EXISTS offers (
            id INTEGER PRIMARY KEY, listing_id INTEGER NOT NULL, buyer_id INTEGER NOT NULL,
            quantity REAL NOT NULL, price REAL NOT NULL, message TEXT DEFAULT '',
            status TEXT DEFAULT 'pending'
        );
        CREATE TABLE IF NOT EXISTS complaints (
            id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, subject TEXT NOT NULL,
            message TEXT NOT NULL, status TEXT DEFAULT 'open'
        );
    ''')
    # Safe migrations: existing users, listings and offers are retained.
    add_column_if_missing(c, 'users', 'phone', "TEXT DEFAULT ''")
    add_column_if_missing(c, 'users', 'location', "TEXT DEFAULT ''")
    add_column_if_missing(c, 'users', 'status', "TEXT DEFAULT 'pending'")
    add_column_if_missing(c, 'listings', 'quality', "TEXT DEFAULT ''")
    add_column_if_missing(c, 'listings', 'location', "TEXT DEFAULT ''")
    add_column_if_missing(c, 'listings', 'description', "TEXT DEFAULT ''")
    add_column_if_missing(c, 'listings', 'status', "TEXT DEFAULT 'active'")
    add_column_if_missing(c, 'offers', 'message', "TEXT DEFAULT ''")
    add_column_if_missing(c, 'offers', 'status', "TEXT DEFAULT 'pending'")
    add_column_if_missing(c, 'offers', 'transaction_status', "TEXT DEFAULT 'not_started'")
    add_column_if_missing(c, 'complaints', 'status', "TEXT DEFAULT 'open'")

    admin = c.execute("SELECT id FROM users WHERE role='admin' LIMIT 1").fetchone()
    if not admin:
        c.execute(
            'INSERT INTO users(name,email,password,role,status) VALUES(?,?,?,?,?)',
            ('Administrator', 'admin@agrilink.local',
             generate_password_hash('Admin@12345'), 'admin', 'active')
        )
    c.commit()
    c.close()


init()


def seed_demo_data():
    """Add labelled demo accounts and sample lots without duplicating existing data."""
    c = conn()
    demo = [
        ('Ravi Kumar', 'farmer.ravi@agrilink.demo', 'Farmer@123', 'farmer', '9876501001', 'Kolar'),
        ('Lakshmi FPO', 'fpo.lakshmi@agrilink.demo', 'Farmer@123', 'farmer', '9876501002', 'Mysuru'),
        ('Suresh Gowda', 'farmer.suresh@agrilink.demo', 'Farmer@123', 'farmer', '9876501003', 'Hassan'),
        ('FreshCart Wholesale', 'buyer.freshcart@agrilink.demo', 'Buyer@123', 'buyer', '9876502001', 'Bengaluru'),
        ('Metro Foods Procurement', 'buyer.metro@agrilink.demo', 'Buyer@123', 'buyer', '9876502002', 'Bengaluru'),
    ]
    ids = {}
    for name, email, password, role, phone, location in demo:
        row = c.execute('SELECT id FROM users WHERE email=?', (email,)).fetchone()
        if row:
            uid = row['id']
        else:
            cur = c.execute(
                'INSERT INTO users(name,email,password,role,phone,location,status) VALUES(?,?,?,?,?,?,?)',
                (name, email, generate_password_hash(password), role, phone, location, 'active')
            )
            uid = cur.lastrowid
        ids[email] = uid

    if c.execute('SELECT COUNT(*) AS n FROM listings').fetchone()['n'] == 0:
        lots = [
            (ids['farmer.ravi@agrilink.demo'], 'Tomato', 85, 'Grade A', 'Kolar APMC', 1850, 'Freshly harvested; packed in ventilated crates.'),
            (ids['farmer.ravi@agrilink.demo'], 'Onion', 120, 'Grade A', 'Kolar APMC', 2450, 'Uniform medium bulbs; ready for dispatch.'),
            (ids['fpo.lakshmi@agrilink.demo'], 'Ragi', 60, 'FAQ', 'Mysuru', 3650, 'Cleaned and sun-dried FPO lot.'),
            (ids['fpo.lakshmi@agrilink.demo'], 'Paddy', 150, 'Grade A', 'Mysuru', 2280, 'Moisture checked; bulk quantity.'),
            (ids['farmer.suresh@agrilink.demo'], 'Potato', 95, 'Grade A', 'Hassan', 1720, 'Sorted table potatoes; 50 kg bags.'),
        ]
        for fid, crop, qty, quality, location, price, description in lots:
            c.execute('''INSERT INTO listings
                (farmer_id,crop,quantity,quality,location,price,description,status)
                VALUES(?,?,?,?,?,?,?, 'active')''',
                (fid, crop, qty, quality, location, price, description))

    if c.execute('SELECT COUNT(*) AS n FROM offers').fetchone()['n'] == 0:
        tomato = c.execute("SELECT id FROM listings WHERE crop='Tomato' ORDER BY id LIMIT 1").fetchone()
        onion = c.execute("SELECT id FROM listings WHERE crop='Onion' ORDER BY id LIMIT 1").fetchone()
        if tomato:
            c.execute('''INSERT INTO offers(listing_id,buyer_id,quantity,price,message,status)
                         VALUES(?,?,?,?,?,'pending')''',
                      (tomato['id'], ids['buyer.freshcart@agrilink.demo'], 20, 1925,
                       'Can arrange pickup tomorrow morning.'))
        if onion:
            c.execute('''INSERT INTO offers(listing_id,buyer_id,quantity,price,message,status)
                         VALUES(?,?,?,?,?,'pending')''',
                      (onion['id'], ids['buyer.metro@agrilink.demo'], 40, 2380,
                       'Requesting a sample lot before repeat procurement.'))
    c.commit()
    c.close()


seed_demo_data()

BASE = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#101b15"><title>{{title}} | AgriLink</title><link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&family=Manrope:wght@500;600;700;800&display=swap" rel="stylesheet"><style>
:root{--bg:#0c1510;--surface:#142119;--cream:#f3f0e5;--muted:#a6b2a6;--line:rgba(222,235,218,.12);--green:#a8c879;--green2:#c8dfa0;--shadow:0 22px 65px rgba(0,0,0,.22)}*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 82% 0%,rgba(91,127,73,.13),transparent 34%),var(--bg);color:var(--cream);font:15px 'DM Sans',sans-serif;line-height:1.6}a{color:var(--green2)}header{min-height:82px;padding:17px max(4.5%,calc((100% - 1240px)/2));display:flex;align-items:center;justify-content:space-between;gap:18px;flex-wrap:wrap;background:rgba(12,21,16,.94);border-bottom:1px solid var(--line)}.brand{display:flex;align-items:center;gap:12px;text-decoration:none;color:var(--cream)}.brand-mark{width:42px;height:42px;border-radius:13px;display:grid;place-items:center;background:linear-gradient(145deg,#d2e5aa,#83a75d);color:#172719;font-size:23px}.logo{font:800 23px 'Manrope',sans-serif;letter-spacing:-1px}.brand small{display:block;color:var(--muted);font-size:10px;letter-spacing:1.5px;text-transform:uppercase}.account{display:flex;align-items:center;gap:13px;color:#d5dfd2;font-size:13px}.account .role{color:var(--green2);text-transform:capitalize}nav{position:sticky;top:0;z-index:7;padding:11px max(4.5%,calc((100% - 1240px)/2));display:flex;gap:7px;flex-wrap:wrap;background:rgba(16,27,21,.96);border-bottom:1px solid var(--line)}nav a{color:#b8c5b8;text-decoration:none;font-size:12px;font-weight:700;padding:9px 14px;border-radius:9px}nav a:hover{color:var(--cream);background:#203328}main{max-width:1240px;margin:35px auto 70px;padding:0 24px;min-height:66vh}h1,h2,h3{font-family:'Manrope',sans-serif;letter-spacing:-.7px;line-height:1.2}h1{font-size:clamp(29px,4vw,43px);margin:0 0 10px;color:var(--cream)}h2{font-size:20px;color:var(--cream);margin:0 0 15px}h3{font-size:16px}.muted{color:var(--muted);font-size:13px}.eyebrow{color:var(--green2);font-size:10px;font-weight:800;letter-spacing:2px;text-transform:uppercase}.hero{position:relative;overflow:hidden;padding:clamp(28px,5vw,56px);border:1px solid #b3d18b28;border-radius:25px;background:radial-gradient(circle at 85% 15%,#789b5538,transparent 31%),linear-gradient(120deg,#203c2b,#14251b 72%);box-shadow:var(--shadow);margin-bottom:25px}.hero:after{content:'✳';position:absolute;right:4%;top:-42px;font-size:230px;color:#d7e8b20b}.hero h1{max-width:720px;font-size:clamp(34px,5vw,57px);margin:12px 0}.hero p{max-width:660px;color:#c0cec0}.hero-actions{display:flex;gap:11px;flex-wrap:wrap;margin-top:24px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:14px;margin:23px 0}.metric-card,.panel,.card{background:linear-gradient(145deg,#1b2b20,#132018);border:1px solid var(--line);border-radius:17px;padding:21px;box-shadow:var(--shadow)}.metric-card .metric{font:800 31px 'Manrope',sans-serif;color:var(--green2);margin-top:6px}.panel{margin-bottom:18px}.card{margin:0}.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:17px}.formgrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.full{grid-column:1/-1}label{display:block;color:#c2d0c2;font-size:11px;font-weight:800}input,select,textarea{width:100%;padding:12px 14px;border:1px solid #34483a;border-radius:10px;margin:7px 0 13px;font:inherit;font-size:14px;background:#0f1a13;color:var(--cream);outline:none}input:focus,select:focus,textarea:focus{border-color:#a8c879;box-shadow:0 0 0 3px #a8c8791c}button,.btn{display:inline-flex;align-items:center;justify-content:center;gap:7px;background:linear-gradient(135deg,#c9dfa0,#9fbe72);color:#182619!important;border:0;padding:11px 17px;border-radius:10px;text-decoration:none;cursor:pointer;font-weight:800;font-size:12px;transition:.18s;box-shadow:0 7px 20px #9dbb6b20}button:hover,.btn:hover{transform:translateY(-2px);filter:brightness(1.06)}button.alt,.btn.alt{background:#2a4030;color:#e4edda!important;border:1px solid #4a6249;box-shadow:none}button.red{background:#7f3934;color:#fff!important}.whatsapp{background:#176b42!important;color:#fff!important;margin:4px 0 10px}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:13px 11px;border-bottom:1px solid var(--line);vertical-align:middle}th{color:#9eae9e;font-size:10px;text-transform:uppercase;letter-spacing:.9px;background:#ffffff05}td{color:#d8e1d5}.flash{padding:13px 16px;background:#354027;border:1px solid #758b4d;border-radius:12px;margin:12px 0;color:#e4edcf}.empty{padding:35px;text-align:center;color:var(--muted);background:#101c14;border:1px dashed #3b5040;border-radius:12px}.badge{display:inline-block;padding:5px 10px;border-radius:30px;background:#293c2b;color:#d3e7ac;font-size:10px;font-weight:800;text-transform:capitalize;border:1px solid #526a42}.section-head{display:flex;justify-content:space-between;align-items:end;gap:12px;flex-wrap:wrap;margin:5px 0 20px}.feature-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin:25px 0}.feature{padding:21px;border:1px solid var(--line);border-radius:16px;background:linear-gradient(145deg,#192a1f,#111e16)}.feature-icon{width:39px;height:39px;border-radius:11px;background:#344a31;color:#d3e6a8;display:grid;place-items:center;font-size:19px;margin-bottom:14px}.feature p{color:var(--muted);font-size:13px;margin-bottom:0}.auth-wrap{display:grid;grid-template-columns:1.1fr .9fr;gap:22px;max-width:980px;margin:30px auto}.auth-story{padding:35px;border-radius:20px;background:radial-gradient(circle at 90% 10%,#819c4b30,transparent 35%),linear-gradient(145deg,#203b2a,#13231a);border:1px solid var(--line)}.auth-story h1{font-size:clamp(29px,4vw,43px)}.auth-form{padding:30px;background:var(--surface);border:1px solid var(--line);border-radius:20px;box-shadow:var(--shadow)}.auth-form h2{font-size:25px}.pill{display:inline-flex;padding:7px 11px;border-radius:30px;background:#d5e8ad16;border:1px solid #c5dd9d33;color:#d5e8ad;font-size:11px;font-weight:700}.auth-form p{font-size:13px;color:var(--muted)}footer{border-top:1px solid var(--line);text-align:center;padding:25px;color:#788779;font-size:11px;margin-top:45px}@media(max-width:780px){.grid,.formgrid,.auth-wrap{grid-template-columns:1fr}.feature-grid{grid-template-columns:1fr}.full{grid-column:auto}main{margin:23px auto;padding:0 15px}.panel,.auth-form{padding:18px}table{display:block;overflow-x:auto;white-space:nowrap}nav{position:static;padding:10px 13px}header{padding:14px 16px}.hero{padding:28px 22px}.account{width:100%;justify-content:space-between}}
</style></head><body><header><a class="brand" href="/"><span class="brand-mark">✳</span><span><span class="logo">AgriLink</span><small>Farm to market, connected</small></span></a>{% if user %}<div class="account"><span>{{user.name}} <span class="role">· {{user.role}}</span></span><a class="btn alt" href="/logout">Log out ↗</a></div>{% endif %}</header>{% if user %}<nav>{% for name,link in nav %}<a href="{{link}}">{{name}}</a>{% endfor %}</nav>{% endif %}<main>{% for m in get_flashed_messages() %}<div class="flash">{{m}}</div>{% endfor %}{% block body %}{% endblock %}</main><footer>AgriLink · Smart Market Linkage &amp; Price Discovery for Farmers · Academic project</footer></body></html>'''


LANDING = '''{% extends 'base' %}{% block body %}<section class="hero"><span class="eyebrow">Smart Market Linkage &amp; Price Discovery</span><h1>From harvest to market.<br><span style="color:#cfe5a5">A clearer way forward.</span></h1><p>AgriLink connects farmers, FPOs and buyers through crop listings, market price intelligence and a transparent offer-to-transaction workflow.</p><div class="hero-actions"><a class="btn" href="/login">Enter AgriLink →</a><a class="btn alt" href="/register">Join the network</a></div></section><div class="section-head"><div><span class="eyebrow">One connected platform</span><h2 style="font-size:27px;margin-top:7px">The tools behind better trade decisions</h2></div><span class="muted">Designed for the agricultural value chain</span></div><div class="feature-grid"><article class="feature"><div class="feature-icon">⌁</div><h3>Market price intelligence</h3><p>Search mandi quotations by commodity, state and district. Review dates and market details before making decisions.</p></article><article class="feature"><div class="feature-icon">▦</div><h3>Produce marketplace</h3><p>Publish available crop lots with quantity, quality, location and expected price per quintal.</p></article><article class="feature"><div class="feature-icon">↔</div><h3>Direct buyer connections</h3><p>Send, receive and respond to offers, then track accepted transactions through completion.</p></article></div><section class="panel" style="display:flex;align-items:center;justify-content:space-between;gap:20px;flex-wrap:wrap"><div><span class="eyebrow">Start using AgriLink</span><h2 style="margin:7px 0">A connected marketplace for every side of the trade.</h2><p class="muted" style="margin:0">Farmers, buyers and administrators each get a dedicated workspace.</p></div><a class="btn" href="/login">Open platform →</a></section>{% endblock %}'''

LOGIN = '''{% extends 'base' %}{% block body %}<div class="auth-wrap"><section class="auth-story"><span class="eyebrow">A smarter agricultural marketplace</span><h1>Better connections.<br>Fairer price discovery.</h1><p>AgriLink brings farmers, FPOs and buyers into one connected workspace to discover produce, compare market quotations and coordinate trade.</p><div class="feature-grid" style="grid-template-columns:1fr 1fr"><div class="feature"><div class="feature-icon">⌁</div><b>Market insights</b><p>Explore mandi quotations.</p></div><div class="feature"><div class="feature-icon">↔</div><b>Direct connections</b><p>Send and manage offers.</p></div></div><span class="pill">● Built for transparent trade</span></section><section class="auth-form"><span class="eyebrow">Welcome back</span><h2>Sign in to AgriLink</h2><p>Use your approved farmer, buyer or administrator account.</p><form method="post"><label>Email address</label><input name="email" type="email" placeholder="you@example.com" required><label>Password</label><input name="password" type="password" placeholder="Enter your password" required><button style="width:100%;margin-top:5px">Continue to dashboard →</button></form><p>New to AgriLink? <a href="/register">Create an account</a></p><p class="muted">Demo administrator: admin@agrilink.local · Password: Admin@12345</p></section></div>{% endblock %}'''

REG = '''{% extends 'base' %}{% block body %}<div class="auth-wrap"><section class="auth-story"><span class="eyebrow">Join the network</span><h1>Bring your produce closer to the right market.</h1><p>Create a farmer or buyer account to access AgriLink's market linkage tools. New registrations are reviewed by the administrator before activation.</p><div class="feature"><div class="feature-icon">✳</div><b>One connected workspace</b><p>Crop listings, buyer offers, market quotations and transaction updates in one place.</p></div></section><section class="auth-form"><span class="eyebrow">Get started</span><h2>Create account</h2><p>Complete your details. Account approval is required.</p><form method="post" class="formgrid"><div class="full"><label>Name / FPO / Business</label><input name="name" placeholder="Your name or organisation" required></div><div class="full"><label>Email</label><input name="email" type="email" placeholder="name@example.com" required></div><div class="full"><label>Password (8+ characters)</label><input name="password" type="password" minlength="8" required></div><div class="full"><label>Account type</label><select name="role"><option value="farmer">Farmer / FPO</option><option value="buyer">Buyer</option></select></div><div><label>Phone</label><input name="phone" placeholder="Optional"></div><div><label>District / Location</label><input name="location" placeholder="e.g. Kolar"></div><div class="full"><button style="width:100%">Submit registration →</button></div></form><p>Already registered? <a href="/login">Sign in</a></p></section></div>{% endblock %}'''

DASH = '''{% extends 'base' %}{% block body %}<h1>{{heading}}</h1><p class="muted">{{sub}}</p><div class="cards">{% for a,b in metrics %}<div class="metric-card"><div class="muted">{{a}}</div><div class="metric">{{b}}</div></div>{% endfor %}</div><div class="grid"><section class="panel"><h2>{{lefttitle}}</h2>{{left|safe}}</section><section class="panel"><h2>{{righttitle}}</h2>{{right|safe}}</section></div>{% endblock %}'''
MARKET = '''{% extends 'base' %}{% block body %}<h1>Mandi price intelligence</h1><p class="muted">Market quotations are displayed in ₹ per quintal where supplied by the feed.</p><section class="panel"><form method="get" class="formgrid"><div><label>Commodity</label><input name="commodity" value="{{commodity}}" placeholder="Tomato"></div><div><label>State</label><input name="state" value="{{state}}" placeholder="Karnataka"></div><div><label>District (optional)</label><input name="district" value="{{district}}"></div><div style="align-self:end"><button>Search live data</button></div></form><p class="muted">{{message}}</p>{% if rows %}<table><tr><th>Date</th><th>Crop</th><th>Market</th><th>District</th><th>Min</th><th>Max</th><th>Modal ₹/q</th></tr>{% for p in rows %}<tr><td>{{p.date}}</td><td>{{p.crop}}</td><td>{{p.market}}</td><td>{{p.district}}</td><td>{{p.min}}</td><td>{{p.max}}</td><td><b>{{p.modal}}</b></td></tr>{% endfor %}</table>{% else %}<div class="empty">Live service returned no rows or is unavailable. No invented prices are shown.</div>{% endif %}</section>{% endblock %}'''
LIST = '''{% extends 'base' %}{% block body %}<h1>Produce marketplace</h1><p class="muted">All listing quantities are in quintals and prices are in rupees per quintal.</p>{% if user.role=='farmer' %}<section class="panel"><h2>Create listing</h2><form method="post" class="formgrid"><div><label>Crop</label><input name="crop" required></div><div><label>Quantity (quintals)</label><input name="quantity" type="number" min="0.1" step="0.1" required></div><div><label>Quality</label><input name="quality"></div><div><label>Market / location</label><input name="location" value="{{user.location}}" required></div><div><label>Expected price ₹/quintal</label><input name="price" type="number" min="1" step="0.01" required></div><div><label>Details</label><input name="description"></div><div class="full"><button>Publish listing</button></div></form></section>{% endif %}<section class="panel"><h2>{% if user.role=='farmer' %}My listings{% else %}Active listings{% endif %}</h2>{% if rows %}<table><tr><th>Crop</th><th>Quantity</th><th>Quality</th><th>Location</th><th>Price ₹/q</th><th>Farmer</th><th>Action</th></tr>{% for l in rows %}<tr><td>{{l.crop}}</td><td>{{l.quantity}} q</td><td>{{l.quality}}</td><td>{{l.location}}</td><td>₹{{l.price}}</td><td>{{l.farmer}}</td><td>{% if user.role=='buyer' and l.farmer_id!=user.id %}<a class="btn" href="/offer/{{l.id}}">Make offer</a>{% else %}—{% endif %}</td></tr>{% endfor %}</table>{% else %}<div class="empty">No listings available.</div>{% endif %}</section>{% endblock %}'''
OFFER = '''{% extends 'base' %}{% block body %}<section class="panel" style="max-width:600px;margin:auto"><h1>Submit offer</h1><p>{{listing.crop}} · {{listing.quantity}} quintals · {{listing.location}} · asking ₹{{listing.price}}/q</p><form method="post"><label>Quantity (quintals)</label><input name="quantity" type="number" min="0.1" max="{{listing.quantity}}" step="0.1" required><label>Offer ₹/quintal</label><input name="price" type="number" min="1" step="0.01" required><label>Message</label><textarea name="message"></textarea><button>Send offer</button></form></section>{% endblock %}'''
OFFERS = '''{% extends 'base' %}{% block body %}<h1>Offers & Transactions</h1><p class="muted">Manage purchase offers, coordinate with trading partners and track deliveries.</p><section class="panel">{% if rows %}<table><tr><th>Crop</th><th>Buyer</th><th>Farmer</th><th>Quantity</th><th>Price / quintal</th><th>Offer status</th><th>Transaction</th><th>Action</th></tr>{% for o in rows %}<tr><td>{{o.crop}}</td><td>{{o.buyer}}</td><td>{{o.farmer}}</td><td>{{o.quantity}} q</td><td>₹{{o.price}}</td><td><span class="badge">{{o.status}}</span></td><td>{{o.transaction_status or 'not_started'}}</td><td>{% if user.role=='farmer' and o.farmer_id==user.id and o.status=='pending' %}<form method="post" action="/offer-action/{{o.id}}/accepted"><button>Accept</button></form><form method="post" action="/offer-action/{{o.id}}/rejected"><button class="red">Reject</button></form>{% else %}—{% endif %}</td></tr>{% if o.status=='accepted' and user.role in ('farmer','buyer') %}<tr><td colspan="8"><div class="card"><h3>Transaction contact details</h3>{% if user.role=='farmer' %}<p><b>Buyer:</b> {{o.buyer}}</p><p><b>Phone:</b> {% if o.buyer_phone %}<a href="tel:{{o.buyer_phone}}">{{o.buyer_phone}}</a>{% else %}Not provided{% endif %}</p>{% if o.buyer_phone|wa_number %}<a class="btn whatsapp" target="_blank" rel="noopener noreferrer" href="https://wa.me/{{o.buyer_phone|wa_number}}?text=Hello%2C%20I%20am%20contacting%20you%20about%20our%20AgriLink%20crop%20transaction.">Chat on WhatsApp</a>{% endif %}<p><b>Location:</b> {{o.buyer_location or 'Not provided'}}</p>{% else %}<p><b>Farmer:</b> {{o.farmer}}</p><p><b>Phone:</b> {% if o.farmer_phone %}<a href="tel:{{o.farmer_phone}}">{{o.farmer_phone}}</a>{% else %}Not provided{% endif %}</p>{% if o.farmer_phone|wa_number %}<a class="btn whatsapp" target="_blank" rel="noopener noreferrer" href="https://wa.me/{{o.farmer_phone|wa_number}}?text=Hello%2C%20I%20am%20contacting%20you%20about%20our%20AgriLink%20crop%20transaction.">Chat on WhatsApp</a>{% endif %}<p><b>Location:</b> {{o.farmer_location or 'Not provided'}}</p>{% endif %}<p class="muted">Coordinate pickup, delivery date, final quantity and payment directly. Contact information is visible only after offer acceptance.</p><p><b>Transaction status:</b> {{o.transaction_status or 'not_started'}}</p>{% if o.transaction_status != 'completed' %}<form method="post" action="/transaction/{{o.id}}/in_progress"><button class="alt">Mark In Progress</button></form><form method="post" action="/transaction/{{o.id}}/completed"><button>Mark Completed</button></form>{% else %}<span class="badge">Transaction completed</span>{% endif %}</div></td></tr>{% endif %}{% endfor %}</table>{% else %}<div class="empty">No offers yet.</div>{% endif %}</section>{% endblock %}'''
ADMIN = '''{% extends 'base' %}{% block body %}<h1>Administrator control panel</h1><div class="cards">{% for a,b in metrics %}<div class="metric-card"><div class="muted">{{a}}</div><div class="metric">{{b}}</div></div>{% endfor %}</div><section class="panel"><h2>Account review & management</h2><table><tr><th>Name</th><th>Email</th><th>Role</th><th>Location</th><th>Status</th><th>Update</th></tr>{% for u in users %}<tr><td>{{u.name}}</td><td>{{u.email}}</td><td>{{u.role}}</td><td>{{u.location}}</td><td>{{u.status}}</td><td>{% if u.role!='admin' %}<form method="post" action="/admin/user/{{u.id}}"><select name="status"><option value="active" {% if u.status=='active' %}selected{% endif %}>Approve / enable</option><option value="pending" {% if u.status=='pending' %}selected{% endif %}>Pending</option><option value="disabled" {% if u.status=='disabled' %}selected{% endif %}>Disable</option></select><button>Save</button></form>{% endif %}</td></tr>{% endfor %}</table></section><section class="panel"><h2>Open complaints</h2>{% if complaints %}<table><tr><th>User</th><th>Subject</th><th>Message</th><th>Action</th></tr>{% for c in complaints %}<tr><td>{{c.name}}</td><td>{{c.subject}}</td><td>{{c.message}}</td><td><form method="post" action="/admin/complaint/{{c.id}}"><button>Resolve</button></form></td></tr>{% endfor %}</table>{% else %}No open reports.{% endif %}</section>{% endblock %}'''

def whatsapp_number(phone):
    """Return a wa.me-compatible number; assume Indian country code for 10-digit numbers."""
    digits = ''.join(ch for ch in str(phone or '') if ch.isdigit())
    if len(digits) == 10:
        return '91' + digits
    if len(digits) == 11 and digits.startswith('0'):
        return '91' + digits[1:]
    if 11 <= len(digits) <= 15:
        return digits
    return ''


app.jinja_env.filters['wa_number'] = whatsapp_number


app.jinja_loader = DictLoader({'base': BASE, 'landing': LANDING, 'login': LOGIN, 'register': REG, 'dash': DASH,
                               'markets': MARKET, 'listings': LIST, 'offer': OFFER,
                               'offers': OFFERS, 'admin': ADMIN})


def user():
    if 'uid' not in session:
        return None
    rows = run('SELECT * FROM users WHERE id=?', (session['uid'],), True)
    return rows[0] if rows else None


def need(*roles):
    def deco(fn):
        @wraps(fn)
        def inner(*args, **kwargs):
            current = user()
            if not current:
                return redirect('/login')
            if current['role'] not in roles:
                return 'Forbidden', 403
            if current['status'] != 'active':
                session.clear()
                flash('Account awaiting approval or disabled.')
                return redirect('/login')
            return fn(*args, **kwargs)
        return inner
    return deco


@app.context_processor
def context():
    current = user()
    nav = []
    if current:
        nav = [('Dashboard', '/dashboard'), ('Market prices', '/markets'), ('Listings', '/listings'), ('Offers', '/offers')]
        if current['role'] == 'farmer':
            nav.insert(2, ('Net return', '/net-return'))
        if current['role'] == 'admin':
            nav = [('Admin', '/admin'), ('Market prices', '/markets'), ('Listings', '/listings'), ('Offers', '/offers')]
        if current['role'] in ('farmer', 'buyer'):
            nav.append(('Report issue', '/report'))
    return {'user': current, 'nav': nav}


@app.route('/')
def home():
    return redirect('/dashboard') if user() else render_template_string(LANDING, title='Welcome')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        f = request.form
        role = f.get('role')
        if role not in ('farmer', 'buyer') or len(f.get('password', '')) < 8:
            flash('Select a valid role and use an 8+ character password.')
        elif not f.get('name', '').strip() or not f.get('email', '').strip():
            flash('Name and email are required.')
        else:
            try:
                run('''INSERT INTO users(name,email,password,role,phone,location,status)
                       VALUES(?,?,?,?,?,?,?)''',
                    (f['name'].strip(), f['email'].strip().lower(),
                     generate_password_hash(f['password']), role,
                     f.get('phone', '').strip(), f.get('location', '').strip(), 'pending'))
                flash('Registration submitted. Admin approval is required.')
                return redirect('/login')
            except sqlite3.IntegrityError:
                flash('Email already registered.')
    return render_template_string(REG, title='Register')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        found = run('SELECT * FROM users WHERE email=?', (request.form.get('email', '').strip().lower(),), True)
        if found and check_password_hash(found[0]['password'], request.form.get('password', '')):
            account = found[0]
            if account['status'] != 'active' and account['role'] != 'admin':
                flash('Your account needs administrator approval.')
            else:
                session.clear()
                session['uid'] = account['id']
                return redirect('/dashboard')
        else:
            flash('Invalid login details.')
    return render_template_string(LOGIN, title='Login')


@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login')


@app.route('/dashboard')
@need('farmer', 'buyer', 'admin')
def dashboard():
    current = user()
    if current['role'] == 'admin':
        return redirect('/admin')
    if current['role'] == 'farmer':
        listing_count = run('SELECT COUNT(*) AS n FROM listings WHERE farmer_id=?', (current['id'],), True)[0]['n']
        offer_count = run('''SELECT COUNT(*) AS n FROM offers
                             JOIN listings ON listings.id=offers.listing_id
                             WHERE listings.farmer_id=?''', (current['id'],), True)[0]['n']
        return render_template_string(DASH, title='Farmer dashboard', heading='Farmer / FPO dashboard',
            sub='Market information, listings and buyer links.',
            metrics=[('My listings', listing_count), ('Offers received', offer_count)],
            lefttitle='Selling tools', left='<p>Compare mandi prices and estimate sale proceeds after expenses.</p><a class="btn" href="/net-return">Net return calculator</a>',
            righttitle='Manage produce', right='<p>Publish crop lots and review buyer offers.</p><a class="btn" href="/listings">My listings</a>')
    listing_count = run("SELECT COUNT(*) AS n FROM listings WHERE status='active'", fetch=True)[0]['n']
    offer_count = run('SELECT COUNT(*) AS n FROM offers WHERE buyer_id=?', (current['id'],), True)[0]['n']
    return render_template_string(DASH, title='Buyer dashboard', heading='Buyer dashboard',
        sub='Procurement and crop sourcing workspace.',
        metrics=[('Available lots', listing_count), ('My offers', offer_count)],
        lefttitle='Find supply', left='<p>Browse farmer produce and compare asking prices.</p><a class="btn" href="/listings">Browse produce</a>',
        righttitle='Offer management', right='<p>Submit offers and follow acceptance.</p><a class="btn" href="/offers">Track offers</a>')


@app.route('/markets')
@need('farmer', 'buyer', 'admin')
def markets():
    commodity = request.args.get('commodity', 'Tomato').strip() or 'Tomato'
    state = request.args.get('state', 'Karnataka').strip() or 'Karnataka'
    district = request.args.get('district', '').strip()
    rows = []
    endpoint = os.getenv('LIVE_MANDI_API_URL', 'https://api.dharun.dev/v1/mandi')
    message = 'Third-party mandi feed. Check the date and market for each quotation.'
    try:
        params = {'commodity': commodity, 'state': state, 'limit': 100}
        if district:
            params['district'] = district
        response = requests.get(endpoint, params=params, timeout=12)
        response.raise_for_status()
        data = response.json()
        raw = data.get('prices', data.get('data', [])) if isinstance(data, dict) else data
        if not isinstance(raw, list):
            raw = []
        for item in raw:
            rows.append({
                'date': item.get('date', item.get('arrival_date', '—')),
                'crop': item.get('commodity', commodity),
                'market': item.get('market', item.get('mandi', '—')),
                'district': item.get('district', '—'),
                'min': item.get('min_price', item.get('minimum_price', '—')),
                'max': item.get('max_price', item.get('maximum_price', '—')),
                'modal': item.get('modal_price', item.get('modal', '—')),
            })
        message = f'{len(rows)} records returned by the configured third-party feed. Verify units and date before trading.'
    except Exception:
        message = 'Live mandi feed is unavailable. Try later or configure LIVE_MANDI_API_URL. No sample prices are substituted.'
    return render_template_string(MARKET, title='Live prices', commodity=commodity,
                                  state=state, district=district, rows=rows, message=message)


@app.route('/net-return', methods=['GET', 'POST'])
@need('farmer')
def netreturn():
    result = None
    if request.method == 'POST':
        try:
            quantity = float(request.form.get('quantity', ''))
            price = float(request.form.get('price', ''))
            transport = float(request.form.get('transport') or 0)
            handling = float(request.form.get('handling') or 0)
            other = float(request.form.get('other') or 0)
            if quantity <= 0 or min(price, transport, handling, other) < 0:
                raise ValueError
            gross = quantity * price
            expenses = transport + handling + other
            result = (gross, expenses, gross - expenses)
        except (TypeError, ValueError):
            flash('Enter valid positive quantity and non-negative price and expense values.')
    return render_template_string('''{% extends 'base' %}{% block body %}<section class="panel" style="max-width:650px;margin:auto"><h1>Net return calculator</h1><p class="muted">For farmers only. Net return = quantity × expected price − total expenses. Quantity is in quintals.</p><form method="post"><label>Quantity in quintals</label><input name="quantity" type="number" min="0.1" step="0.1" required><label>Expected price ₹/quintal</label><input name="price" type="number" min="0" step="0.01" required><label>Transport ₹</label><input name="transport" type="number" min="0" step="0.01" value="0"><label>Handling / storage ₹</label><input name="handling" type="number" min="0" step="0.01" value="0"><label>Other cost ₹</label><input name="other" type="number" min="0" step="0.01" value="0"><button>Calculate net return</button></form>{% if result is not none %}<div class="card"><p>Gross sale value: <b>₹{{'%.2f'|format(result[0])}}</b></p><p>Total expenses: <b>₹{{'%.2f'|format(result[1])}}</b></p><div class="metric">Net return: ₹{{'%.2f'|format(result[2])}}</div></div>{% endif %}</section>{% endblock %}''', title='Net return', result=result)


@app.route('/listings', methods=['GET', 'POST'])
@need('farmer', 'buyer', 'admin')
def listings():
    current = user()
    if request.method == 'POST':
        if current['role'] != 'farmer':
            return 'Forbidden', 403
        try:
            quantity = float(request.form.get('quantity', ''))
            price = float(request.form.get('price', ''))
            crop = request.form.get('crop', '').strip()
            location = request.form.get('location', '').strip()
            if not crop or not location or quantity <= 0 or price <= 0:
                raise ValueError
            run('''INSERT INTO listings(farmer_id,crop,quantity,quality,location,price,description,status)
                   VALUES(?,?,?,?,?,?,?,'active')''',
                (current['id'], crop, quantity, request.form.get('quality', '').strip(),
                 location, price, request.form.get('description', '').strip()))
            flash('Listing created and saved. Quantity is recorded in quintals.')
            return redirect('/listings')
        except (TypeError, ValueError):
            flash('Enter a crop, location, valid positive quantity and positive price.')
    if current['role'] == 'farmer':
        rows = run('''SELECT listings.*, users.name AS farmer FROM listings
                      JOIN users ON users.id=listings.farmer_id
                      WHERE listings.farmer_id=? ORDER BY listings.id DESC''', (current['id'],), True)
    else:
        rows = run('''SELECT listings.*, users.name AS farmer FROM listings
                      JOIN users ON users.id=listings.farmer_id
                      WHERE listings.status='active' ORDER BY listings.id DESC''', fetch=True)
    return render_template_string(LIST, title='Listings', rows=rows)


@app.route('/offer/<int:lid>', methods=['GET', 'POST'])
@need('buyer')
def offer(lid):
    found = run('''SELECT listings.*, users.name AS farmer FROM listings
                   JOIN users ON users.id=listings.farmer_id
                   WHERE listings.id=? AND listings.status='active' ''', (lid,), True)
    if not found:
        return 'Listing unavailable', 404
    listing = found[0]
    if request.method == 'POST':
        try:
            quantity = float(request.form.get('quantity', ''))
            price = float(request.form.get('price', ''))
            if quantity <= 0 or quantity > listing['quantity'] or price <= 0:
                raise ValueError
            run('''INSERT INTO offers(listing_id,buyer_id,quantity,price,message,status,transaction_status)
                   VALUES(?,?,?,?,?,'pending','not_started')''',
                (lid, user()['id'], quantity, price, request.form.get('message', '').strip()))
            flash('Offer sent to farmer.')
            return redirect('/offers')
        except (TypeError, ValueError):
            flash('Quantity must be positive and within the available lot; price must be positive.')
    return render_template_string(OFFER, title='Offer', listing=listing)


@app.route('/offers')
@need('farmer', 'buyer', 'admin')
def offers():
    current = user()
    sql = '''SELECT offers.*, listings.crop, listings.farmer_id,
                    f.name AS farmer, f.phone AS farmer_phone, f.location AS farmer_location,
                    b.name AS buyer, b.phone AS buyer_phone, b.location AS buyer_location
             FROM offers
             JOIN listings ON listings.id=offers.listing_id
             JOIN users f ON f.id=listings.farmer_id
             JOIN users b ON b.id=offers.buyer_id'''
    if current['role'] == 'farmer':
        rows = run(sql + ' WHERE listings.farmer_id=? ORDER BY offers.id DESC', (current['id'],), True)
    elif current['role'] == 'buyer':
        rows = run(sql + ' WHERE offers.buyer_id=? ORDER BY offers.id DESC', (current['id'],), True)
    else:
        rows = run(sql + ' ORDER BY offers.id DESC', fetch=True)
    return render_template_string(OFFERS, title='Offers', rows=rows)


@app.route('/offer-action/<int:oid>/<action>', methods=['POST'])
@need('farmer')
def offer_action(oid, action):
    if action not in ('accepted', 'rejected'):
        return 'Invalid offer action', 400
    offer_row = run('''SELECT offers.id, offers.status, listings.farmer_id
                       FROM offers JOIN listings ON listings.id=offers.listing_id
                       WHERE offers.id=?''', (oid,), True)
    if not offer_row:
        return 'Offer not found', 404
    record = offer_row[0]
    if record['farmer_id'] != user()['id']:
        return 'Forbidden', 403
    if record['status'] != 'pending':
        flash('This offer has already been processed.')
        return redirect('/offers')
    run('UPDATE offers SET status=? WHERE id=?', (action, oid))
    flash('Offer accepted. Contact details are now visible to both parties.' if action == 'accepted' else 'Offer rejected.')
    return redirect('/offers')


@app.route('/transaction/<int:oid>/<status>', methods=['POST'])
@need('farmer', 'buyer')
def update_transaction(oid, status):
    if status not in ('in_progress', 'completed'):
        return 'Invalid transaction status', 400
    found = run('''SELECT offers.*, listings.farmer_id
                   FROM offers JOIN listings ON listings.id=offers.listing_id
                   WHERE offers.id=?''', (oid,), True)
    if not found:
        return 'Transaction not found', 404
    record = found[0]
    current = user()
    if current['id'] not in (record['farmer_id'], record['buyer_id']):
        return 'Forbidden', 403
    if record['status'] != 'accepted':
        return 'Offer has not been accepted', 400
    # Do not allow a completed transaction to be moved backwards.
    if record['transaction_status'] == 'completed' and status != 'completed':
        flash('A completed transaction cannot be moved backwards.')
        return redirect('/offers')
    run('UPDATE offers SET transaction_status=? WHERE id=?', (status, oid))
    flash('Transaction status updated.')
    return redirect('/offers')


@app.route('/report', methods=['GET', 'POST'])
@need('farmer', 'buyer')
def report():
    if request.method == 'POST':
        subject = request.form.get('subject', '').strip()
        message = request.form.get('message', '').strip()
        if not subject or not message:
            flash('Please enter a subject and details.')
        else:
            run('INSERT INTO complaints(user_id,subject,message) VALUES(?,?,?)',
                (user()['id'], subject, message))
            flash('Issue sent to administrator.')
            return redirect('/dashboard')
    return render_template_string('''{% extends 'base' %}{% block body %}<section class="panel" style="max-width:600px;margin:auto"><h1>Report an issue</h1><form method="post"><label>Subject</label><input name="subject" required><label>Details</label><textarea name="message" required></textarea><button>Submit</button></form></section>{% endblock %}''', title='Report')


@app.route('/admin')
@need('admin')
def admin():
    users = run('SELECT * FROM users ORDER BY id DESC', fetch=True)
    complaints = run("SELECT complaints.*, users.name FROM complaints JOIN users ON users.id=complaints.user_id WHERE complaints.status='open' ORDER BY complaints.id DESC", fetch=True)
    metrics = [
        ('Accounts', len(users)),
        ('Farmers', sum(row['role'] == 'farmer' for row in users)),
        ('Buyers', sum(row['role'] == 'buyer' for row in users)),
        ('Pending', sum(row['status'] == 'pending' for row in users)),
    ]
    return render_template_string(ADMIN, title='Admin', users=users, complaints=complaints, metrics=metrics)


@app.route('/admin/user/<int:uid>', methods=['POST'])
@need('admin')
def userstatus(uid):
    status = request.form.get('status')
    if status not in ('active', 'pending', 'disabled'):
        return 'Invalid account status', 400
    run("UPDATE users SET status=? WHERE id=? AND role!='admin'", (status, uid))
    flash('Account status saved.')
    return redirect('/admin')


@app.route('/admin/complaint/<int:cid>', methods=['POST'])
@need('admin')
def complaint(cid):
    run("UPDATE complaints SET status='resolved' WHERE id=?", (cid,))
    flash('Complaint resolved.')
    return redirect('/admin')


@app.route('/health')
def health():
    return {'status': 'ok', 'service': 'AgriLink'}


if __name__ == '__main__':
    print('Admin login: admin@agrilink.local / Admin@12345')
    app.run(host='0.0.0.0', port=int(os.getenv('PORT', 5000)), debug=False)
