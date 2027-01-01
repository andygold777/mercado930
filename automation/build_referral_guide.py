#!/usr/bin/env python3
"""Genera la guía gratuita de Mercado 930. Uso: python3 automation/build_referral_guide.py"""
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "bot" / "assets" / "guia_5_reglas_zuri.pdf"
SITE = "https://andygold777.github.io/mercado930/"
def yt(v, t): return f"https://www.youtube.com/watch?v={v}&t={t}s"
def art(s): return SITE + "aprende/" + s + "/"

rules = [
 dict(
  title="Espera la confirmación; no persigas la apertura",
  vid="oyxLPuhnB7M", t=2778, date="29 de diciembre de 2026",
  says="Al detectar una posible compra en NAS100 y luego otra en SPX, Coach Zuri pidió esperar el retroceso, revisar el tiempo de la vela y no entrar hasta dar la señal.",
  why="Que el precio empiece a moverse no basta para entrar. Separar la idea de la ejecución te ayuda a no perseguir una vela que ya avanzó y a conservar un plan de salida.",
  checks=["Identifica si ves una posible compra o una posible venta.","Espera el retroceso y revisa cuánto le queda a la vela.","Si el precio se fue sin ti, déjalo pasar y espera la siguiente oportunidad."],
  links=[("Leer: esperar el retroceso y la señal ATM",art("esperar-retroceso-y-confirmacion-atm-spx-nas100"))]),
 dict(
  title="Empareja SPX con NAS100 o US30",
  vid="Or3PKqruydQ", t=2461, date="16 de diciembre de 2026",
  says="Coach Zuri explicó que prefiere operar SPX emparejado con otro índice mediante señales ATM o VG. SPX a veces sigue a US30 y otras veces a NAS100.",
  why="Como no sabes de antemano a cuál seguirá SPX, mirar los tres índices juntos te da más contexto. Es un filtro para decidir, no una garantía de que la operación salga bien.",
  checks=["Pon en pantalla US30, SPX y NAS100.","Busca si otro índice acompaña la señal de SPX en la misma dirección.","Si no hay acompañamiento, espera; no fuerces la entrada."],
  links=[("Ver el video: por qué emparejar SPX","https://www.youtube.com/shorts/lZBrz19SV7E")]),
 dict(
  title="No operes cuando el rango es demasiado estrecho",
  vid="vYl8RFfoIxo", t=2483, date="30 de diciembre de 2026",
  says="Coach Zuri mostró un movimiento muy pequeño en US30 comparado con lo habitual. Dijo que el rango era demasiado estrecho y que no iba a tocar ninguna cuenta.",
  why="Explicó que importa tanto saber qué operaciones tomar como saber cuáles dejar pasar. Quedarse fuera también es parte del plan.",
  checks=["Compara el movimiento del día con el habitual.","Revisa si aparecen alertas ATM.","Si el rango sigue muy pequeño, no operes."],
  links=[("Leer: cuándo no operar el rango estrecho en US30",art("cuando-no-operar-rango-estrecho-us30-930-ny"))]),
 dict(
  title="Busca 1%, arriesga poco y detente",
  vid="u3NiIE_QvNY", t=3045, date="28 de diciembre de 2026",
  says="Coach Zuri pidió dejar de buscar entre 7% y 10% en un día y fijar la meta en 1%. El 15 de diciembre recomendó mantener un riesgo constante de 1% o 0.5%.",
  why="Buscar ganancias mayores hace más difícil saber cuándo parar. Mientras más arriesgas, más pesan las emociones.",
  checks=["Calcula tu operación con un riesgo máximo de 1% y define tu salida si pierdes.","No subas el riesgo para recuperar una pérdida.","Si llegas a tu meta de 1% en el día, termina la sesión."],
  links=[("Leer: riesgo del 1% y control de emociones",art("riesgo-1-porciento-y-demo-controlar-emociones"))]),
 dict(
  title="Separa tus cuentas y practica primero",
  vid="u3NiIE_QvNY", t=1940, date="28 de diciembre de 2026",
  says="Coach Zuri pidió dedicar una cuenta a sus sesiones, separada de la personal. El 15 de diciembre recomendó que quienes empiezan practiquen primero.",
  why="Separar las cuentas ayuda a evitar decisiones impulsivas. La práctica permite conocer tu riesgo antes de usar dinero real.",
  checks=["Abre una cuenta de práctica y opera ahí las primeras sesiones.","Define qué cuenta usarás solo para seguir la sesión en vivo.","Anota tus operaciones y revisa si cumpliste las cinco reglas."],
  links=[("Leer: cómo practicar antes de usar dinero real",art("riesgo-1-porciento-y-demo-controlar-emociones"))]),
];

TOTAL=8
def foot(n): return f'<footer><span>Mercado 930 · VG</span><span>{n} / {TOTAL}</span></footer>'
def head(): return '<header><span>MERCADO <b>930</b></span><span>Apertura de las 9:30 NY</span></header>'


import base64, io
from PIL import Image
def _cover_image():
 with Image.open(ROOT/"site/assets/andres-vg.jpg") as im:
  w,h=im.size
  c=im.convert("RGB").crop((0,int(h*.04),w,int(h*.69)))
  b=io.BytesIO(); c.save(b,"JPEG",quality=90)
 return "data:image/jpeg;base64,"+base64.b64encode(b.getvalue()).decode()
COVER=_cover_image()

pages=[]
pages.append(f'''<section class="page dark cover">
<div class="brand"><img class="logo" src="{ROOT}/bot/assets/logo.jpg"><div><div class="bname">Mercado 930</div><div class="bsub">Guía gratuita · VG</div></div></div>

<h1>Las 5 reglas de Coach Zuri para la apertura de las 9:30&nbsp;NY</h1>
<div class="coverphoto"><img src="{COVER}"></div>
<p class="covertext">Lecciones de sus sesiones en vivo para repasar antes de cada apertura.</p>
<div class="author">Preparada por Andrés Higuera</div>
</section>''')

toc="".join(f'<a class="toc" href="#r{i+1}"><span class="num">{i+1}</span><span>{r["title"]}</span></a>' for i,r in enumerate(rules))
pages.append(f'''<section class="page">{head()}
<div class="kicker">ANTES DE LAS 9:30</div>
<h2>Primero el plan, después la entrada</h2>
<p class="lead">La apertura puede moverse rápido. Esta guía reúne cinco ideas que Coach Zuri explicó en vivo para decidir con más orden.</p>
{toc}
<div class="note"><h3>Cómo usar esta guía</h3><p>Lee una regla y abre el enlace para ver el momento original o la lección relacionada. Usa la última página como repaso en cada sesión.</p></div>
<p class="small">Resúmenes en español de las sesiones en vivo de Coach Zuri, con fechas según la hora de Nueva York.</p>
{foot(2)}</section>''')

for i,r in enumerate(rules):
 checks="".join(f'<li><span class="box"></span><span>{c}</span></li>' for c in r["checks"])
 links=list(r["links"])+[("Ver el momento original en YouTube",yt(r["vid"],r["t"]))]
 ls="".join(f'<a class="link" href="{u}"><span>{label}</span><span>↗</span></a>' for label,u in links)
 pages.append(f'''<section class="page" id="r{i+1}">{head()}
<div class="ruletop"><div class="bignum">0{i+1}</div><div class="kicker">REGLA {i+1} DE 5</div></div>
<h2>{r["title"]}</h2>
<div class="said"><div class="label">LO QUE ENSEÑÓ COACH ZURI</div><p>{r["says"]}</p><div class="date">En vivo del {r["date"]}</div></div>
<h3>Por qué importa</h3><p>{r["why"]}</p>
<h3>Antes de entrar, revisa</h3><ul class="check">{checks}</ul>
<div class="links">{ls}</div>
{foot(i+3)}</section>''')

summary=[
"Esperé el retroceso y la confirmación, sin perseguir el precio.",
"Comparé SPX con NAS100 y US30.",
"Revisé que el rango no fuera demasiado estrecho.",
"Calculé mi riesgo de 1% o menos y definí cuándo detenerme.",
"Confirmé en qué cuenta voy a operar.",
]
pages.append(f'''<section class="page dark final">{head()}
<div class="kicker">TU REPASO DIARIO</div>
<h2>Las cinco reglas, en una sola mirada</h2>
<ul class="check">{''.join(f'<li><span class="box"></span><span>{s}</span></li>' for s in summary)}</ul>
<div class="cta"><h3>Empieza con Coach Zuri en 3 pasos</h3><p>Sigue el en vivo de las 9:30 NY, revisa cómo abrir tu cuenta y encuentra las herramientas para practicar.</p>
<a class="button" href="{SITE}empieza/">Abrir la ruta de 3 pasos →</a></div>
<div class="legal"><p>Algunos enlaces son de afiliado y puedo recibir comisión sin costo extra para ti.</p><p>Solo educativo.</p></div>
{foot(8)}</section>''')

css=f'''
@font-face{{font-family:Display;src:url("file://{ROOT}/bot/assets/fonts/PlayfairDisplay-VariableFont_wght.ttf");font-weight:400 900}}
@page{{size:130mm 220mm;margin:0}}
*{{box-sizing:border-box;margin:0;padding:0}}
html,body{{background:#F6EFE1}}
body{{font-family:"Albert Sans",sans-serif;color:#243140;-webkit-print-color-adjust:exact;print-color-adjust:exact}}
.page{{width:130mm;height:220mm;position:relative;overflow:hidden;padding:9mm 8mm 15mm;break-after:page;background:#F6EFE1;display:flex;flex-direction:column}}
.page:last-child{{break-after:auto}}
.dark{{background:#0E1A26;color:#FFFDF7}}
header{{display:flex;justify-content:space-between;align-items:center;border-bottom:.25mm solid #C49A45;padding-bottom:3mm;margin-bottom:5.5mm;font-size:8.5pt;font-weight:600;letter-spacing:.04em}}
header b{{color:#9A7330}}.dark header b{{color:#E8C97A}}
header span:last-child{{font-weight:400;letter-spacing:0}}
footer{{position:absolute;bottom:6mm;left:8mm;right:8mm;border-top:.2mm solid #DCCBA8;padding-top:2.3mm;display:flex;justify-content:space-between;font-size:8pt;color:#6B6052}}
.dark footer{{border-color:#3b4652;color:#D8CBB0}}
.kicker{{font-size:8.8pt;letter-spacing:.12em;font-weight:700;color:#9A7330}}
.dark .kicker{{color:#E8C97A}}
h1,h2,h3,.bname,.bignum{{font-family:Display,serif}}
h1{{font-size:29pt;line-height:1.04;margin:2.5mm 0 5mm;font-weight:700}}
h2{{font-size:22pt;line-height:1.08;margin:2mm 0 4.5mm;color:#0E1A26;font-weight:700}}
.dark h2{{color:#FFFDF7}}
h3{{font-size:13.5pt;line-height:1.2;margin:4mm 0 1.8mm;color:#112A23}}
p{{font-size:11.5pt;line-height:1.4}}
.cover{{padding-top:9mm}}
.brand{{display:flex;gap:3mm;align-items:center;margin-bottom:7mm}}
.logo{{width:15mm;height:15mm;border-radius:50%;object-fit:cover;border:.3mm solid #C49A45}}
.bname{{font-size:17pt;font-weight:700}}.bsub{{font-size:9pt;color:#E8C97A;margin-top:.5mm}}
.coverphoto{{flex:1;min-height:0;border-radius:3mm;overflow:hidden;border:.3mm solid #C49A45}}
.coverphoto img{{width:100%;height:100%;object-fit:cover;object-position:50% 32%;display:block}}
.covertext{{margin-top:4mm;color:#F4E8D0;font-size:11.5pt}}
.author{{margin-top:3mm;font-size:9.5pt;color:#E8C97A;font-weight:600}}
.lead{{margin-bottom:5mm}}
.toc{{display:flex;align-items:center;gap:3.5mm;background:#FFFDF7;border:.2mm solid #E3CE9E;border-radius:2.5mm;padding:2.6mm 3mm;margin-bottom:2.3mm;text-decoration:none;color:#0E1A26;font-size:11.5pt;font-weight:600;line-height:1.2}}
.num{{flex:none;width:8mm;height:8mm;border-radius:50%;background:#112A23;color:#E8C97A;display:flex;align-items:center;justify-content:center;font-weight:700}}
.note{{margin-top:3mm;background:#E4EFE9;border-radius:2.5mm;padding:0 4mm 3.5mm}}
.note h3{{padding-top:3mm;margin-top:0}}
.small{{font-size:9pt;line-height:1.4;color:#6B6052;margin-top:auto}}
.ruletop{{display:flex;align-items:center;gap:3mm}}
.bignum{{font-size:25pt;line-height:1;color:#1F5E4E;font-weight:700}}
.said{{background:#112A23;color:#FFFDF7;border-radius:3mm;padding:4mm}}
.label{{font-size:8pt;letter-spacing:.1em;color:#E8C97A;font-weight:700;margin-bottom:2mm}}
.date{{font-size:9pt;color:#E8C97A;margin-top:2.5mm;font-weight:600}}
.check{{list-style:none}}
.check li{{display:flex;gap:2.7mm;align-items:flex-start;font-size:11.3pt;line-height:1.32;margin-bottom:2.3mm}}
.box{{flex:none;width:3.6mm;height:3.6mm;border:.4mm solid #1F5E4E;border-radius:.8mm;margin-top:.8mm;background:#FFFDF7}}
.links{{margin-top:auto}}
.link{{display:flex;justify-content:space-between;gap:2mm;align-items:center;text-decoration:none;background:#FFFDF7;border:.25mm solid #C49A45;border-radius:2mm;padding:2.2mm 3mm;margin-top:1.8mm;color:#0E1A26;font-size:10pt;line-height:1.2;font-weight:600}}
.final h3{{color:#0E1A26}}
.final .check{{margin-top:2mm}}
.final .check li{{padding-bottom:3mm;margin-bottom:3mm;border-bottom:.2mm solid #334150;font-size:12pt}}
.final .box{{background:transparent;border-color:#E8C97A}}
.cta{{background:#F6EFE1;color:#243140;border-radius:3mm;padding:1mm 4.5mm 4.5mm;margin-top:2mm}}
.cta p{{margin-bottom:3.5mm}}
.button{{display:block;text-align:center;background:#1F5E4E;color:white;text-decoration:none;font-weight:700;font-size:12pt;padding:3.2mm;border-radius:2mm}}
.legal{{margin-top:auto;font-size:8.5pt;line-height:1.4;color:#D8CBB0}}
.legal p{{font-size:8.7pt;margin-top:1.5mm}}

.page > *, .said > *, .cta > *, .note > *{{flex-shrink:0}}
h2{{font-size:22pt;margin:2mm 0 5mm}}
p{{font-size:12pt;line-height:1.42}}
.check li{{font-size:11.8pt;margin-bottom:2.6mm}}
.said{{padding:4.5mm}}
.links{{margin-top:auto;padding-top:2mm;margin-bottom:2mm}}
.link{{font-size:10.5pt;padding:2.6mm 3mm}}
.toc{{padding:2.5mm 3mm}}
.final .check li{{padding-bottom:2.4mm;margin-bottom:2.4mm}}
.final .cta{{padding-bottom:5mm}}
h1{{font-size:28pt}}
.coverphoto img{{object-fit:cover;object-position:50% 50%}}
'''
doc=f'<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Las 5 reglas de Coach Zuri para la apertura de las 9:30 NY</title><style>{css}</style></head><body>{"".join(pages)}</body></html>'
if __name__=="__main__":
 from weasyprint import HTML
 HTML(string=doc.replace('src="/','src="file:///'),base_url=str(ROOT)).write_pdf(str(OUT))
 print(OUT)
