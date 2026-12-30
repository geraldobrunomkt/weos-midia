"""Mantém a agenda do TikTok @agenciaweos no Buffer (conta do GB Play).
O plano aceita 10 posts agendados por vez: a cada execução, encaixa os próximos da agenda.
Lê reels-teste/tiktok/agenda.json, registra em reels-teste/tiktok/feitos.json. Vídeos na release 'tiktok-fila'.
Uso: tiktok_fila.py            encaixa o que couber
     tiktok_fila.py --ver      só mostra"""
import os, sys, json, datetime, urllib.request, urllib.error

ORG, CANAL, MAX = "6af1e795baac66d7fc0eb700", "6b2fefcd01be4a856c0ad433", 10
BASE = "https://github.com/geraldobrunomkt/weos-midia/releases/download/tiktok-fila/"
P = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "reels-teste", "tiktok")
AG, FE = os.path.join(P, "agenda.json"), os.path.join(P, "feitos.json")
U = datetime.timezone.utc
# rodada 2: em 29/12 o Geraldo apagou os 22 da rodada 1; o que saiu antes disso não conta como feito
RODADA = datetime.datetime(2026, 12, 30, 2, 0, tzinfo=U)
data = lambda s: datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(U)


def q(s, v=None):
    r = urllib.request.Request("https://api.buffer.com", data=json.dumps({"query": s, "variables": v or {}}).encode(),
                               headers={"Authorization": "Bearer " + os.environ["BUFFER_API_KEY_GBPLAY"],
                                        "Content-Type": "application/json", "User-Agent": "weos/1.0"})
    try:
        d = json.loads(urllib.request.urlopen(r, timeout=120).read())
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Buffer {e.code}: {e.read().decode('utf-8', 'replace')[:600]}")
    if d.get("errors"):
        raise SystemExit("Buffer: " + json.dumps(d["errors"], ensure_ascii=False)[:600])
    return d["data"]


def posts():
    d = q("query($i:PostsInput!){posts(first:100,input:$i){edges{node{id status dueAt text}}}}",
          {"i": {"organizationId": ORG, "filter": {"channelIds": [CANAL]}}})
    return [e["node"] for e in d["posts"]["edges"]]


def no_ar(u):
    try:
        return urllib.request.urlopen(urllib.request.Request(u, method="HEAD"), timeout=60).status == 200
    except urllib.error.HTTPError:
        return False


agenda = json.load(open(AG, encoding="utf-8"))
feitos = json.load(open(FE, encoding="utf-8")) if os.path.exists(FE) else {}
no_buffer = posts()
if "--ver" in sys.argv:
    for p in sorted(no_buffer, key=lambda p: p["dueAt"] or ""):
        print(p["status"], p["dueAt"], p["id"], (p["text"] or "")[:60])
    sys.exit()
vagas = MAX - sum(p["status"] in ("scheduled", "sending") for p in no_buffer)
for a in agenda:
    if vagas <= 0:
        break
    if a["arquivo"] in feitos:
        continue
    igual = [p for p in no_buffer if (p["text"] or "").strip() == a["legenda"].strip()
             and p["dueAt"] and data(p["dueAt"]) >= RODADA]
    if igual:  # já está no Buffer: só registra, nunca duplica
        feitos[a["arquivo"]] = {"id": igual[0]["id"], "quando": igual[0]["dueAt"]}
        continue
    if not no_ar(BASE + a["arquivo"]):
        print("ainda não subiu:", a["arquivo"])
        break  # não fura a ordem
    quando = max(data(a["quando"]), datetime.datetime.now(U) + datetime.timedelta(minutes=2))
    r = q("mutation($i:CreatePostInput!){createPost(input:$i){... on PostActionSuccess{post{id status dueAt}} ... on MutationError{message}}}",
          {"i": {"channelId": CANAL, "text": a["legenda"], "schedulingType": "automatic", "needsApproval": False,
                 "mode": "customScheduled", "dueAt": quando.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                 "assets": [{"video": {"url": BASE + a["arquivo"], "metadata": {"thumbnailOffset": 0}}}]}})["createPost"]
    if "post" not in r:
        print("ERRO", a["arquivo"], r.get("message"))
        break
    feitos[a["arquivo"]] = {"id": r["post"]["id"], "quando": r["post"]["dueAt"]}
    json.dump(feitos, open(FE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("programado", a["arquivo"], r["post"]["dueAt"], r["post"]["status"])
    vagas -= 1
json.dump(feitos, open(FE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"{len(feitos)} de {len(agenda)} no Buffer")
