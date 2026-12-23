"""Agenda no Buffer (@agenciaweos) os stories de stories/agenda/*.json que ainda não foram agendados.

Cada story sai 2 minutos depois do anterior. O registro fica em stories/agendados.json, então rodar de novo não duplica:
se uma rodada parar no meio, a próxima completa só o que falta. A chave vem do secret BUFFER_API_KEY_WEOS.
"""
import json, os, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

CANAL, ORG = "6ae8d59be29c69a1713c2564", "6ae8d5185c4ab6da379f7af6"
S = Path("stories")
REG = S / "agendados.json"
PAGES = "https://geraldobrunomkt.github.io/weos-midia/stories"
RAW = f"https://raw.githubusercontent.com/geraldobrunomkt/weos-midia/{os.environ['COMMIT']}/stories"
NATAL = timezone(timedelta(hours=-3))
iso = lambda t: t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def chamar(q, v):
    req = urllib.request.Request("https://api.buffer.com", data=json.dumps({"query": q, "variables": v}).encode(), headers={
        "Authorization": "Bearer " + os.environ["BUFFER_API_KEY_WEOS"].strip(), "Content-Type": "application/json", "User-Agent": "weos-stories/1.0"})
    for t in range(4):
        try:
            r = json.load(urllib.request.urlopen(req, timeout=40))
            break
        except Exception as e:
            # só repete quando o pedido foi recusado antes de valer (429/503); em outro erro o story pode ter entrado
            if getattr(e, "code", 0) not in (429, 503) or t == 3:
                raise
            time.sleep(20 * (t + 1))
    if r.get("errors"):
        raise RuntimeError(json.dumps(r["errors"], ensure_ascii=False)[:500])
    return r["data"]


def base(id_, fotos):
    """Link do Pages (o de sempre), só quando ele já serve exatamente estas imagens; passou de 5 minutos, usa o link direto do GitHub."""
    fim = time.time() + 300
    while time.time() < fim:
        try:
            if all(urllib.request.urlopen(f"{PAGES}/{id_}/{f.name}", timeout=20).read() == f.read_bytes() for f in fotos):
                return PAGES
        except Exception:
            pass
        time.sleep(10)
    return RAW


def ja_no_buffer():
    """Horário -> id do que está marcado no canal, pra não duplicar se o registro se perder."""
    d = chamar("query($i:PostsInput!){posts(first:100,input:$i){edges{node{id dueAt}}}}",
               {"i": {"organizationId": ORG, "filter": {"channelIds": [CANAL], "status": ["scheduled"]}}})
    return {e["node"]["dueAt"]: e["node"]["id"] for e in d["posts"]["edges"]}


def main():
    reg = json.loads(REG.read_text(encoding="utf8"))
    agora = datetime.now(NATAL)
    erros = []
    marcados = None
    for arq in sorted((S / "agenda").glob("d-*.json")):
        id_ = arq.stem
        ag = json.loads(arq.read_text(encoding="utf8"))
        fotos = sorted((S / id_).glob("[0-9][0-9].jpg"))
        falta = [f for f in fotos if f"{id_}/{f.stem}" not in reg]
        t0 = datetime.fromisoformat(ag["inicio"])
        if not falta or t0.date() < agora.date():
            continue
        if len(fotos) != ag["total"]:
            erros.append(f"{id_}: {len(fotos)} imagens, esperava {ag['total']}"); continue
        marcados = ja_no_buffer() if marcados is None else marcados
        link = base(id_, fotos)
        if t0 < agora + timedelta(minutes=8):
            t0 = agora.replace(second=0, microsecond=0) + timedelta(minutes=15)
        try:
            for i, f in enumerate(fotos):
                chave, quando = f"{id_}/{f.stem}", iso(t0 + timedelta(minutes=2 * i))
                if chave in reg:
                    continue
                if quando in marcados:
                    reg[chave] = marcados[quando]; print(chave, "já estava no Buffer"); continue
                d = chamar("""mutation($i: CreatePostInput!) { createPost(input: $i) {
                  ... on PostActionSuccess { post { id status dueAt } } ... on MutationError { message } } }""",
                  {"i": {"channelId": CANAL, "text": "", "assets": [{"image": {"url": f"{link}/{id_}/{f.name}"}}], "mode": "customScheduled",
                         "dueAt": quando, "schedulingType": "automatic", "needsApproval": False,
                         "metadata": {"instagram": {"type": "story", "shouldShareToFeed": False}}}})["createPost"]
                if "post" not in d:
                    raise RuntimeError(d.get("message"))
                reg[chave] = d["post"]["id"]
                REG.write_text(json.dumps(reg, indent=1), encoding="utf8")
                print(chave, d["post"]["status"], d["post"]["dueAt"])
        except Exception as e:
            erros.append(f"{id_}: {e}")
        REG.write_text(json.dumps(reg, indent=1), encoding="utf8")
    if erros:
        raise SystemExit("\n".join(erros))
    print("tudo agendado")


main()
