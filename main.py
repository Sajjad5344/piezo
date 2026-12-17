"""Piezo impact monitor for ESP32 + MicroPython.

Starts a small Wi-Fi access point and serves a live browser dashboard.
"""
import network
import socket
import time
from machine import ADC, Pin

AP_SSID = "Piezo-ESP32"
AP_PASSWORD = "piezo1234"
ADC_PIN = 34  # ESP32 ADC1 input-only pin; change for your board if needed.
SAMPLE_MS = 20

adc = ADC(Pin(ADC_PIN))
adc.atten(ADC.ATTN_11DB)
try:
    adc.width(ADC.WIDTH_12BIT)
except AttributeError:
    pass

ap = network.WLAN(network.AP_IF)
ap.active(True)
ap.config(essid=AP_SSID, password=AP_PASSWORD, authmode=network.AUTH_WPA_WPA2_PSK)
while not ap.active():
    time.sleep_ms(100)

PAGE = """<!doctype html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>پایشگر پیزو</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#101827;color:#eef4ff;font:16px system-ui,sans-serif;padding:24px}
main{max-width:900px;margin:auto}.card{background:#1b293b;border:1px solid #31435a;border-radius:16px;padding:20px;margin:14px 0}
h1{margin:0 0 8px;color:#70d6c4}.muted{color:#a9b9cc}.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}
.label{color:#a9b9cc;font-size:14px}.value{font-size:30px;font-weight:700;margin-top:6px}canvas{width:100%;height:260px;display:block}button{border:0;border-radius:9px;padding:10px 16px;background:#70d6c4;color:#10202c;font-weight:700;cursor:pointer}
</style></head><body><main><h1>پایشگر پیزوسرامیکی</h1>
<p class="muted">به پیزو ضربهٔ سبک بزنید یا آن را فشار دهید؛ داده‌ها هر ۲۰ میلی‌ثانیه به‌روز می‌شوند.</p>
<section class="card stats"><div><div class="label">مقدار ADC</div><div class="value" id="raw">—</div></div>
<div><div class="label">ولتاژ تقریبی ورودی</div><div class="value"><span id="volts">—</span> V</div></div>
<div><div class="label">بیشینهٔ تغییر اخیر</div><div class="value" id="peak">—</div></div></section>
<section class="card"><canvas id="plot" width="900" height="260"></canvas><p class="muted">نمودار تغییر مقدار ADC نسبت به خط پایه</p></section>
<section class="card"><button onclick="resetPeak()">صفر کردن بیشینه</button> <span class="muted" id="status">در حال اتصال…</span></section>
</main><script>
const rawEl=document.getElementById('raw'),vEl=document.getElementById('volts'),pEl=document.getElementById('peak'),statusEl=document.getElementById('status');
const canvas=document.getElementById('plot'),ctx=canvas.getContext('2d');let data=[],baseline=null,peak=0;
function draw(){const w=canvas.width,h=canvas.height;ctx.clearRect(0,0,w,h);ctx.strokeStyle='#31435a';ctx.beginPath();ctx.moveTo(0,h/2);ctx.lineTo(w,h/2);ctx.stroke();ctx.strokeStyle='#70d6c4';ctx.lineWidth=2;ctx.beginPath();data.forEach((n,i)=>{const x=i*w/Math.max(data.length-1,1),y=h/2-n*(h*.42)/2048;i?ctx.lineTo(x,y):ctx.moveTo(x,y)});ctx.stroke()}
async function poll(){try{const r=await fetch('/data',{cache:'no-store'});const d=await r.json();if(baseline===null)baseline=d.raw;const delta=d.raw-baseline;rawEl.textContent=d.raw;vEl.textContent=(d.raw*3.3/4095).toFixed(3);peak=Math.max(peak,Math.abs(delta));pEl.textContent=Math.round(peak);data.push(delta);if(data.length>180)data.shift();draw();statusEl.textContent='زنده · هر ۲۰ ms';}catch(e){statusEl.textContent='ارتباط قطع شد؛ تلاش دوباره…'}setTimeout(poll,20)}
function resetPeak(){peak=0;baseline=Number(rawEl.textContent)||0;pEl.textContent='0'}poll();
</script></body></html>"""


def send(conn, status, content_type, body):
    if isinstance(body, str):
        body = body.encode()
    header = "HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %d\r\nConnection: close\r\nAccess-Control-Allow-Origin: *\r\n\r\n" % (status, content_type, len(body))
    conn.send(header.encode())
    conn.send(body)

sock = socket.socket()
sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
sock.bind(("0.0.0.0", 80))
sock.listen(2)
print("Wi-Fi:", AP_SSID, "password:", AP_PASSWORD)
print("Open http://%s" % ap.ifconfig()[0])

while True:
    conn, addr = sock.accept()
    try:
        conn.settimeout(2)
        request = conn.recv(1024).decode("utf-8", "ignore")
        if request.startswith("GET /data"):
            value = adc.read()
            send(conn, "200 OK", "application/json", '{"raw":%d}' % value)
        elif request.startswith("GET /"):
            send(conn, "200 OK", "text/html; charset=utf-8", PAGE)
        else:
            send(conn, "404 Not Found", "text/plain; charset=utf-8", "Not found")
    except Exception as exc:
        print("Request error:", exc)
    finally:
        conn.close()
