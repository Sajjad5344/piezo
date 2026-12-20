"""ESP32 + HX711 load-cell monitor, MicroPython, with a live HTML dashboard."""
import network
import socket
import time
from machine import Pin

AP_SSID = "HX711-ESP32"
AP_PASSWORD = "piezo1234"
DOUT_PIN = 16
SCK_PIN = 17
# Calibrate this: raw-count change per gram. Until calibrated, dashboard shows raw counts.
COUNTS_PER_GRAM = 1.0

# HX711 channel A, gain 128. DOUT becomes low when a conversion is ready.
dout = Pin(DOUT_PIN, Pin.IN, Pin.PULL_UP)
sck = Pin(SCK_PIN, Pin.OUT, value=0)

def read_raw(timeout_ms=1200):
    start = time.ticks_ms()
    while dout.value():
        if time.ticks_diff(time.ticks_ms(), start) > timeout_ms:
            raise OSError("HX711 timeout: check power, DOUT and load cell")
        time.sleep_ms(1)
    value = 0
    for _ in range(24):
        sck.value(1)
        value = (value << 1) | dout.value()
        sck.value(0)
    # 25th pulse selects channel A, gain 128 for next conversion.
    sck.value(1)
    sck.value(0)
    if value & 0x800000:
        value -= 0x1000000
    return value

def read_average(count=3):
    total = 0
    for _ in range(count):
        total += read_raw()
    return total // count

# Start AP
ap = network.WLAN(network.AP_IF)
ap.active(True)
ap.config(essid=AP_SSID, password=AP_PASSWORD, authmode=network.AUTH_WPA_WPA2_PSK)
while not ap.active():
    time.sleep_ms(100)

try:
    tare_offset = read_average(5)
except Exception as exc:
    print("HX711 not ready during startup:", exc)
    tare_offset = 0

PAGE = """<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ترازوی HX711</title>
<style>*{box-sizing:border-box}body{margin:0;padding:24px;background:#101827;color:#eef4ff;font:16px system-ui,sans-serif}main{max-width:900px;margin:auto}.card{background:#1b293b;border:1px solid #31435a;border-radius:16px;padding:20px;margin:14px 0}h1{color:#70d6c4}.muted{color:#a9b9cc}.value{font-size:32px;font-weight:700;margin:8px 0}.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}button{border:0;border-radius:9px;padding:11px 18px;background:#70d6c4;color:#10202c;font-weight:700;cursor:pointer}canvas{width:100%;height:260px;display:block}</style></head>
<body><main><h1>اندازه‌گیری نیرو / وزن با HX711</h1><p class="muted">برای صفر کردن، سکو را خالی کنید و دکمهٔ صفر را بزنید.</p>
<section class="card stats"><div><div class="muted">وزن تقریبی</div><div class="value"><span id="weight">—</span> g</div></div><div><div class="muted">خوانش خام HX711</div><div class="value" id="raw">—</div></div></section>
<section class="card"><canvas id="plot" width="900" height="260"></canvas><p class="muted">تغییر خام نسبت به نقطهٔ صفر</p></section><section class="card"><button onclick="tare()">صفر کردن (Tare)</button> <span id="status" class="muted">در حال اتصال…</span></section>
<p class="muted">مقدار گرم فقط پس از کالیبراسیون معتبر است. HX711 برای لودسل پل‌مقاومتی است؛ پیزو را به ورودی‌های A+/A− وصل نکنید.</p></main>
<script>const w=document.getElementById('weight'),r=document.getElementById('raw'),s=document.getElementById('status'),c=document.getElementById('plot'),x=c.getContext('2d');let a=[];
function draw(){let W=c.width,H=c.height;x.clearRect(0,0,W,H);x.strokeStyle='#70d6c4';x.beginPath();a.forEach((v,i)=>{let px=i*W/Math.max(a.length-1,1),py=H/2-v*(H*.42)/8388608;i?x.lineTo(px,py):x.moveTo(px,py)});x.stroke()}
async function poll(){try{let d=await(await fetch('/data',{cache:'no-store'})).json();r.textContent=d.raw;w.textContent=d.grams===null?'کالیبره‌نشده':d.grams.toFixed(2);a.push(d.delta);if(a.length>180)a.shift();draw();s.textContent='آنلاین';}catch(e){s.textContent='خطای ارتباط یا HX711؛ بررسی سیم‌کشی'}setTimeout(poll,250)}
async function tare(){s.textContent='در حال صفر کردن…';try{await fetch('/tare');s.textContent='صفر شد';}catch(e){s.textContent='خطا در صفر کردن'}}poll();</script></body></html>"""

def send(conn, status, content_type, body):
    if isinstance(body, str):
        body = body.encode()
    conn.send(("HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %d\r\nConnection: close\r\nCache-Control: no-store\r\n\r\n" % (status, content_type, len(body))).encode())
    conn.send(body)

def json_data():
    global tare_offset
    raw = read_average(2)
    delta = raw - tare_offset
    grams = delta / COUNTS_PER_GRAM if COUNTS_PER_GRAM else None
    grams_json = "null" if grams is None else "%.3f" % grams
    return '{"raw":%d,"delta":%d,"grams":%s}' % (raw, delta, grams_json)

sock = socket.socket()
sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
sock.bind(("0.0.0.0", 80))
sock.listen(2)
print("Wi-Fi:", AP_SSID, "password:", AP_PASSWORD)
print("Open http://%s" % ap.ifconfig()[0])
while True:
    conn, addr = sock.accept()
    try:
        conn.settimeout(3)
        request = conn.recv(1024).decode("utf-8", "ignore")
        if request.startswith("GET /data"):
            try:
                send(conn, "200 OK", "application/json", json_data())
            except Exception as exc:
                send(conn, "503 Service Unavailable", "application/json", '{"error":"%s"}' % str(exc))
        elif request.startswith("GET /tare"):
            try:
                tare_offset = read_average(8)
                send(conn, "200 OK", "application/json", '{"tare":%d}' % tare_offset)
            except Exception as exc:
                send(conn, "503 Service Unavailable", "application/json", '{"error":"%s"}' % str(exc))
        elif request.startswith("GET /"):
            send(conn, "200 OK", "text/html; charset=utf-8", PAGE)
        else:
            send(conn, "404 Not Found", "text/plain; charset=utf-8", "Not found")
    except Exception as exc:
        print("Request error:", exc)
    finally:
        conn.close()
