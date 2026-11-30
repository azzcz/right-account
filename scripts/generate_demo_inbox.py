"""Generate the SIMULATED demo mailbox data/demo_inbox/*.eml (byte-deterministic).

One email per insurer carrying its October 2026 statement (the files in data/raw/), plus distractors that the
classifier must ignore: a client sending a car photo, an industry newsletter PDF that is not a statement, and a
meeting reminder with no attachment. Emails 09-12 are client emails for the Retention tab (no attachments): a price
complaint, a cancellation-form request, a service complaint and a neutral address change that must NOT be flagged. Run: python scripts/generate_demo_inbox.py (newsletter PDF needs reportlab).
"""
from __future__ import annotations

import io
import struct
import zlib
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "demo_inbox"
TO = "Mediadora Silva & Filhos <geral@silvaefilhos.example>"

STATEMENTS = [
    ("01", "atlantica_seguros_extrato_2026-10.pdf", "Atlântica Seguros <comissoes@atlantica-seguros.example>",
     "Extrato de comissões — outubro 2026", "Mon, 02 Nov 2026 09:14:00 +0000"),
    ("02", "lusitania_protecao_extrato_comissoes_2026-10.pdf", "Lusitânia Proteção <mediadores@lusitania-protecao.example>",
     "Lusitânia Proteção | Extrato de comissões 10/2026", "Tue, 03 Nov 2026 10:02:00 +0000"),
    ("04", "tejo_vida_nao_vida_comissoes_2026-10.xlsx", "Tejo Vida & Não Vida <extratos@tejovida.example>",
     "Comissões outubro", "Wed, 04 Nov 2026 16:40:00 +0000"),
    ("05", "norte_mutua_extrato_2026-10.xlsx", "Norte Mútua <mediacao@nortemutua.example>",
     "Extrato mediador 2026-10", "Thu, 05 Nov 2026 08:05:00 +0000"),
    ("07", "algarve_garantia_comissoes_202610.csv", "Algarve Garantia <comissoes@algarvegarantia.example>",
     "Ficheiro de comissões 202610", "Fri, 06 Nov 2026 11:30:00 +0000"),
]
MIME = {".pdf": ("application", "pdf"), ".xlsx": ("application", "vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        ".csv": ("text", "csv"), ".png": ("image", "png")}


def tiny_png(w=48, h=32) -> bytes:
    raw = b"".join(b"\x00" + bytes(v for x in range(w) for v in ((x * 5) % 256, 100 + y, 160)) for y in range(h))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def newsletter_pdf() -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(60, 780, "Newsletter Mediação Hoje — novembro 2026")
    c.setFont("Helvetica", 11)
    for i, line in enumerate(["Novas regras de formação contínua para mediadores.",
                              "Agenda: conferência anual do setor, 20 de novembro, Lisboa.",
                              "Dica do mês: digitalize o arquivo de apólices."]):
        c.drawString(60, 740 - 20 * i, line)
    c.save()
    return buf.getvalue()


def message(n: str, sender: str, subject: str, date: str, body: str, attachments: list[tuple[str, bytes]]) -> bytes:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"] = sender, TO, subject, date
    m["Message-ID"] = f"<demo-{n}@rightaccount.example>"
    m.set_content(body)
    for name, data in attachments:
        mt, st = MIME[Path(name).suffix.lower()]
        m.add_attachment(data, maintype=mt, subtype=st, filename=name)
    if m.is_multipart():
        m.set_boundary(f"==demo-boundary-{n}==")
    return m.as_bytes(policy=SMTP)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for p in OUT.glob("*.eml"):
        p.unlink()
    for n, fname, sender, subject, date in STATEMENTS:
        body = ("Exmos. Senhores,\n\nSegue em anexo o extrato de comissões do mês de outubro de 2026.\n\n"
                "Com os melhores cumprimentos,\nDepartamento de Mediação")
        (OUT / f"{n}_statement_{fname.split('_')[0]}.eml").write_bytes(
            message(n, sender, subject, date, body, [(fname, (RAW / fname).read_bytes())]))
    (OUT / "03_client_car_photo.eml").write_bytes(message(
        "03", "João Ferreira <joao.ferreira@mail.example>", "Fotografia do carro (sinistro)",
        "Tue, 03 Nov 2026 18:22:00 +0000", "Boa tarde, envio a fotografia do carro como pediram. Obrigado, João",
        [("foto_carro.png", tiny_png())]))
    (OUT / "06_newsletter.eml").write_bytes(message(
        "06", "Mediação Hoje <newsletter@mediacaohoje.example>", "Newsletter de novembro",
        "Thu, 05 Nov 2026 07:00:00 +0000", "A newsletter deste mês segue em PDF.",
        [("newsletter_novembro_2026.pdf", newsletter_pdf())]))
    (OUT / "08_meeting_reminder.eml").write_bytes(message(
        "08", "Ana Silva <ana@silvaefilhos.example>", "Reunião de equipa sexta-feira",
        "Fri, 06 Nov 2026 09:00:00 +0000", "Lembrete: reunião de equipa sexta às 10h.", []))
    clients = [  # (n, sender, subject, date, body) — names/policies match data/raw/carteira_apolices_2026-10.csv
        ("09", "Rui Manuel Tavares Lopes <rui.lopes@mail.example>", "Aumento do seguro automóvel",
         "Mon, 09 Nov 2026 10:12:00 +0000",
         "Boa tarde,\n\nRecebi o aviso de renovação do seguro do carro e o preço subiu imenso face ao ano passado. "
         "Assim está muito caro; já me ofereceram mais barato noutra seguradora.\n\nCumprimentos,\nRui Lopes"),
        ("10", "Teresa Cristina Faria Nogueira <teresa.nogueira@mail.example>", "Formulário de anulação",
         "Tue, 10 Nov 2026 15:40:00 +0000",
         "Bom dia,\n\nPodem enviar-me o formulário de anulação da apólice de habitação? Quero cancelar no fim "
         "do período.\n\nObrigada,\nTeresa Nogueira"),
        ("11", "Paulo Jorge Antunes Brito <paulo.brito@mail.example>", "Reclamação — sinistro sem resposta",
         "Wed, 11 Nov 2026 09:05:00 +0000",
         "Exmos. Senhores,\n\nVenho apresentar uma reclamação: participei o sinistro do carro há cinco semanas e "
         "ninguém me respondeu. Estou muito insatisfeito com o serviço.\n\nPaulo Brito"),
        ("12", "Inês Margarida Rocha Pinto <ines.pinto@mail.example>", "Alteração de morada",
         "Thu, 12 Nov 2026 11:30:00 +0000",
         "Olá,\n\nMudei de casa. A nova morada é Rua das Flores 12, 2750 Cascais. Podem atualizar nas minhas "
         "apólices, por favor?\n\nObrigada,\nInês"),
    ]
    for n, sender, subject, date, body in clients:
        (OUT / f"{n}_client_email.eml").write_bytes(message(n, sender, subject, date, body, []))
    print(f"wrote {len(list(OUT.glob('*.eml')))} emails to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
