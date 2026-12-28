"""Roda no GitHub Actions. Sai 1 por período: manhã (9h45), tarde (14h45) e noite (19h45), horário de Natal.
Publica como REEL DE TESTE (trial reel) no @agenciaweos tudo que estiver em:
  1) reels-teste/para-postar/  (upload pelo site, até 25 MB)
  2) release 'reels-teste-fila' (vídeos grandes)
Sempre por video_url: o envio direto do arquivo ignora o modo teste e sai reel normal (16/12).
UM vídeo por execução (vários juntos ficam zerados, 17/12). Depois de publicado, apaga o vídeo e registra em reels-teste/publicados.json."""
import os, re, sys, json, time, subprocess, urllib.request, urllib.parse, urllib.error, datetime

IG = "17841416894516802"
V = "v22.0"
TAG = "reels-teste-fila"
REPO = os.environ.get("GITHUB_REPOSITORY", "geraldobrunomkt/weos-midia")
GRAD = os.environ.get("GRADUACAO", "MANUAL")
TK = os.environ["FACEBOOK_ACCESS_TOKEN"]
PASTA = "reels-teste/para-postar"
REG = "reels-teste/publicados.json"
VIDEO = (".mp4", ".mov")


def req(method, url, data=None):
    r = urllib.request.Request(url, data=data, method=method)
    try:
        with urllib.request.urlopen(r, timeout=120) as resp:
            out = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        out = json.loads(e.read())
    out.pop("paging", None)
    return out


def graph(method, path, params):
    q = urllib.parse.urlencode(dict(params, access_token=TK))
    if method == "GET":
        return req("GET", f"https://graph.facebook.com/{V}/{path}?{q}")
    return req("POST", f"https://graph.facebook.com/{V}/{path}", q.encode())


def publicar(url, legenda=""):
    c = graph("POST", f"{IG}/media", {
        "media_type": "REELS", "video_url": url, "caption": legenda,
        "trial_params": json.dumps({"graduation_strategy": GRAD}),
    })
    if "id" not in c:
        raise RuntimeError(f"container: {c.get('error', c)}")
    for _ in range(90):
        s = graph("GET", c["id"], {"fields": "status_code,status"})
        if s.get("status_code") == "FINISHED":
            break
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"processamento: {s}")
        time.sleep(10)
    else:
        raise RuntimeError("processamento demorou demais")
    p = graph("POST", f"{IG}/media_publish", {"creation_id": c["id"]})
    if "id" not in p:
        raise RuntimeError(f"publish: {p.get('error', p)}")
    m = graph("GET", p["id"], {"fields": "permalink,timestamp"})
    return {"media_id": p["id"], "permalink": m.get("permalink"), "timestamp": m.get("timestamp")}


def gh(*args):
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def periodo(d):
    """3 por dia (pedido do Geraldo em 25/12): 1 manhã, 2 tarde, 3 noite."""
    # Recuperação autorizada: manhã de 28/12/2026 pode sair ao meio-dia.
    # A mesma janela é usada na contagem do registro, evitando duplicação.
    if d.date() == datetime.date(2026, 12, 28) and d.hour == 12:
        return 1
    for n, ini, fim in ((1, 9, 12), (2, 14, 17), (3, 19, 22)):
        if ini <= d.hour < fim:
            return n
    return 0


def liberado(nome, agora, per):
    """Nome AAAAMMDD-P-assunto.mp4 só sai a partir daquele dia e período (atrasado sai no próximo). Sem data: sai na ordem."""
    m = re.match(r"(\d{8})-([123])-", nome)
    return not m or (m[1], int(m[2])) <= (agora.strftime("%Y%m%d"), per)


def registrar(reg, nome, r):
    reg.append({"arquivo": nome, **r,
                "publicado_em": datetime.datetime.utcnow().isoformat() + "Z"})
    json.dump(reg, open(REG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def main():
    reg = json.load(open(REG, encoding="utf-8")) if os.path.exists(REG) else []
    # intervalo mínimo entre testes: a execução reserva (:37) não pode soltar outro logo depois
    if reg and os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch":
        ult = datetime.datetime.fromisoformat(reg[-1]["publicado_em"].rstrip("Z"))
        if datetime.datetime.utcnow() - ult < datetime.timedelta(minutes=170):
            print("último teste saiu há menos de 3 h: espera o próximo horário")
            return
    agora = datetime.datetime.utcnow() - datetime.timedelta(hours=3)
    manual = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
    per = periodo(agora)
    if not manual:
        if not per:
            print("fora dos horários (9h-12h, 14h-17h, 19h-22h): não posta")
            return
        saidas = [datetime.datetime.fromisoformat(x["publicado_em"].rstrip("Z")) - datetime.timedelta(hours=3) for x in reg]
        if any(d.date() == agora.date() and periodo(d) == per for d in saidas):
            print("já saiu o teste deste período: espera o próximo")
            return
    falhas = 0
    if os.path.isdir(PASTA):
        for nome in sorted(os.listdir(PASTA)):
            if not nome.lower().endswith(VIDEO):
                continue
            arq = os.path.join(PASTA, nome)
            leg = os.path.splitext(arq)[0] + ".txt"
            legenda = open(leg, encoding="utf-8").read().strip() if os.path.exists(leg) else ""
            url = f"https://raw.githubusercontent.com/{REPO}/main/" + urllib.parse.quote(arq)
            try:
                r = publicar(url, legenda)
                print(f"OK {nome}: {r['permalink']}")
                subprocess.run(["git", "rm", "-q", arq], check=True)
                if os.path.exists(leg):
                    subprocess.run(["git", "rm", "-q", leg], check=True)
                registrar(reg, nome, r)
                print("um por horário: o resto fica pro próximo")
                return
            except Exception as e:
                falhas += 1
                print(f"FALHOU {nome}: {e}")
    try:
        assets = json.loads(gh("release", "view", TAG, "--json", "assets"))["assets"]
    except subprocess.CalledProcessError:
        assets = []
    nomes = {a["name"]: a for a in assets}
    for a in sorted(assets, key=lambda x: x["name"]):
        nome = a["name"]
        if not nome.lower().endswith(VIDEO):
            continue
        if not manual and not liberado(nome, agora, per):
            print(f"{nome}: programado pra depois")
            continue
        legenda = ""
        leg = os.path.splitext(nome)[0] + ".txt"
        if leg in nomes:
            os.makedirs("/tmp/leg", exist_ok=True)
            gh("release", "download", TAG, "-p", leg, "-D", "/tmp/leg", "--clobber")
            legenda = open(f"/tmp/leg/{leg}", encoding="utf-8").read().strip()
        try:
            r = publicar(a["url"], legenda)
            print(f"OK {nome}: {r['permalink']}")
            gh("release", "delete-asset", TAG, nome, "-y")
            if leg in nomes:
                gh("release", "delete-asset", TAG, leg, "-y")
            registrar(reg, nome, r)
            print("um por horário: o resto fica pro próximo")
            return
        except Exception as e:
            falhas += 1
            print(f"FALHOU {nome}: {e}")
    print(f"publicados agora: {len(reg)} no total")
    if falhas:
        sys.exit(1)


if __name__ == "__main__":
    main()
