"""English rendering of the PT-PT user messages produced by core (warnings and input errors).

Core writes messages in PT-PT (the broker's language). The UI is English-first, so `to_en()` maps every known
message template to English. Unknown messages are returned unchanged (never dropped)."""
from __future__ import annotations

import re

_X = r"(.+?)"
PATTERNS: list[tuple[str, str]] = [
    (rf"^Recibo {_X} \({_X}\): a linha correspondente do extrato está ilegível \({_X}\) — não conferido, verifique à mão\.$",
     r"Receipt \1 (\2): the matching statement line is unreadable (\3) — not checked, verify by hand."),
    (rf"^{_X}: estorno de {_X} na apólice {_X} \({_X}\) sem recibo correspondente — confirme o estorno; não entra no valor a receber\.$",
     r"\1: clawback of \2 on policy \3 (\4) with no matching receipt — confirm the clawback; not counted as owed."),
    (rf"^Sem taxa acordada para {_X} / {_X}: apólice {_X} não verificada$",
     r"No agreed rate for \1 / \2: policy \3 not checked"),
    (rf"^Sem taxa acordada para {_X} / {_X}: recibo {_X}$", r"No agreed rate for \1 / \2: receipt \3"),
    (rf"^{_X}: {_X} recibo\(s\) cobrado\(s\) mas nenhum extrato carregado para esta seguradora — não verificados\.$",
     r"\1: \2 collected receipt(s) but no statement uploaded for this insurer — not checked."),
    (r"^Tabela de taxas acordadas vazia ou inválida: não é possível calcular comissões esperadas\.$",
     "Agreed-rate table is empty or invalid: expected commissions cannot be computed."),
    (rf"^{_X}: ficheiro de recibos ilegível\. Exporte-o de novo em CSV ou Excel\.$",
     r"\1: receipts file is unreadable. Export it again as CSV or Excel."),
    (rf"^{_X}: ficheiro repetido \(idêntico a {_X}\) — ignorado para não contar as comissões duas vezes\.$",
     r"\1: repeated file (identical to \2) — skipped so commissions are not counted twice."),
    (rf"^{_X}: erro inesperado ao ler o ficheiro; ficheiro ignorado\.$", r"\1: unexpected error reading the file; file skipped."),
    (rf"^{_X}: o extrato de {_X} já foi carregado \({_X}\) — {_X} recibos repetidos\. Ficheiro ignorado \(extrato duplicado\)\.$",
     r"\1: the \2 statement was already uploaded (\3) — \4 repeated receipts. File skipped (duplicate statement)."),
    (rf"^{_X}: extrato de {_X} de período diferente \({_X}\) de outro extrato da mesma seguradora \({_X}\) — ficheiro ignorado\.$",
     r"\1: \2 statement for a different period (\3) than another statement from the same insurer (\4) — file skipped."),
    (rf"^{_X} recibo\(s\) cobrado\(s\) noutro mês e pago\(s\) neste extrato — normal, conferido\(s\) como os restantes\.$",
     r"\1 receipt(s) collected in another month and paid on this statement — normal, checked like the others."),
    (rf"^{_X}: seguradora '{_X}' desconhecida \(não está nas taxas nem nos recibos\) — {_X} linha\(s\) ignorada\(s\)\.$",
     r"\1: unknown insurer '\2' (not in the rates or receipts) — \3 line(s) skipped."),
    (rf"^{_X}: parece um extrato retificativo de {_X} — {_X} linha\(s\) nova\(s\) ou alterada\(s\) incluída\(s\); as linhas iguais ao extrato principal foram ignoradas\.$",
     r"\1: looks like a correction statement from \2 — \3 new or changed line(s) included; lines identical to the main statement were ignored."),
    (rf"^{_X}: recibo {_X} \(apólice {_X}\) pago e estornado no mesmo extrato — sem efeito, nada a reclamar\.$",
     r"\1: receipt \2 (policy \3) paid and reversed on the same statement — no effect, nothing to claim."),
    (rf"^{_X}: estorno de {_X} sem n\.º de recibo na apólice {_X} \({_X}\) — confirme a que recibo corresponde\. A rever: não incluído na reclamação nem no email\.$",
     r"\1: clawback of \2 without a receipt no. on policy \3 (\4) — confirm which receipt it belongs to. Needs review: not included in the claim or the email."),
    (rf"^{_X}: apólice {_X} — prémio ou taxa do extrato diferente do esperado, mas a comissão paga está certa; nada a reclamar\.$",
     r"\1: policy \2 — statement premium or rate differs from expected, but the commission paid is right; nothing to claim."),
    (r"^Nenhum extrato pôde ser lido\. Verifique os ficheiros carregados\.$",
     "No statement could be read. Check the uploaded files."),
    (rf"^Recibos de outros períodos excluídos da conferência: {_X}\.$",
     r"Receipts from other periods excluded from the check: \1."),
    (rf"^{_X}: o extrato é de {_X} mas os recibos cobrados são de outro período — seguradora NÃO conferida\. Carregue o extrato ou os recibos certos\.$",
     r"\1: the statement is for \2 but the collected receipts are for another period — insurer NOT checked. Upload the right statement or receipts."),
    (rf"^{_X}: não há nenhum recibo cobrado desta seguradora no ficheiro de recibos — seguradora NÃO conferida \(confirme se exportou todas as seguradoras\)\.$",
     r"\1: the receipts file has no collected receipts for this insurer — insurer NOT checked (check that you exported all insurers)."),
    (rf"^{_X}: linha {_X} ignorada \(apólice, seguradora ou prémio ilegível\) — confirme à mão\.$",
     r"\1: row \2 skipped (unreadable policy, insurer or premium) — check by hand."),
    (rf"^{_X}: recibo {_X} repetido \(linha {_X} igual a linha {_X}\) — contado uma só vez\.$",
     r"\1: receipt \2 repeated (row \3 same as row \4) — counted once."),
    (rf"^{_X}: o ficheiro de recibos não tem nenhum recibo \(só cabeçalho ou linhas ilegíveis\)\. Exporte novamente os recibos cobrados do período\.$",
     r"\1: the receipts file has no receipts (header only or unreadable rows). Export the period's collected receipts again."),
    (rf"^{_X}: não encontrei as colunas obrigatórias \(seguradora, apólice, recibo, prémio comercial\)\. Exporte a lista de recibos cobrados do seu programa de gestão em CSV ou Excel com estas colunas, ou experimente os dados de demonstração\.$",
     r"\1: required columns not found (insurer, policy, receipt, commercial premium). Export the collected-receipts list from your management system as CSV or Excel with these columns, or try the demo data."),
    (rf"^{_X}: Coluna de prémio usada: '{_X}' \(ignoradas: {_X}\)\. Confirme que é o prémio comercial\.$",
     r"\1: premium column used: '\2' (ignored: \3). Check it is the commercial premium."),
    (rf"^{_X}: Só existe '{_X}' \(inclui impostos\): não serve de base à comissão\.$",
     r"\1: only '\2' exists (includes taxes): it cannot be the commission base."),
    (rf"^{_X}: {_X} \(apólice {_X}, recibo {_X}\) não lida — valor ilegível em {_X}\. Confirme esta linha à mão\.$",
     r"\1: \2 (policy \3, receipt \4) not read — unreadable value in \5. Check this line by hand."),
    (rf"^{_X}: ficheiro demasiado longo para a extração com IA — só a primeira parte foi lida\.$",
     r"\1: file too long for AI extraction — only the first part was read."),
    (rf"^{_X}: {_X} linha\(s\) devolvidas pela IA rejeitadas \(não encontradas no documento\)\.$",
     r"\1: \2 line(s) returned by the AI rejected (not found in the document)."),
    (rf"^{_X}: soma das comissões lidas \({_X}\) difere do TOTAL do próprio extrato \({_X}\)\. Há linhas que não foram lidas corretamente — confirme antes de reclamar\.$",
     r"\1: sum of commissions read (\2) differs from the statement's own TOTAL (\3). Some lines were not read correctly — check before claiming."),
    (rf"^{_X}: ficheiro vazio\.$", r"\1: empty file."),
    (rf"^{_X}: o ficheiro parece danificado ou não é um extrato em PDF, Excel ou CSV\. Abra-o no computador e volte a exportar\.$",
     r"\1: the file looks damaged or is not a PDF, Excel or CSV statement. Open it and export it again."),
    (rf"^{_X}: PDF sem texto \(provavelmente digitalizado\)\. Peça à seguradora o extrato em PDF original, Excel ou CSV\.$",
     r"\1: PDF without text (probably scanned). Ask the insurer for the original PDF, Excel or CSV statement."),
    (rf"^{_X}: seguradora não identificada no ficheiro; assumido '{_X}'$", r"\1: insurer not identified in the file; assumed '\2'"),
    (rf"^{_X}: não foi possível ler a tabela deste ficheiro\.$", r"\1: could not read the table in this file."),
    (rf"^{_X}: não foi possível encontrar uma tabela de comissões neste ficheiro\.$",
     r"\1: no commission table found in this file."),
    (rf"^{_X}: formato desconhecido lido por mapeamento automático de colunas — confirme os valores\.$",
     r"\1: unknown format read by automatic column mapping — check the values."),
    (rf"^{_X}: extraído com IA \(dados enviados à API Anthropic\) — confirme os valores\.$",
     r"\1: extracted with AI (data sent to the Anthropic API) — check the values."),
    (rf"^{_X}: extração com IA falhou\.$", r"\1: AI extraction failed."),
    (rf"^{_X}: lido por IA \({_X}; texto do ficheiro enviado a esse fornecedor\) — confirme os valores\.$",
     r"\1: read by AI (\2; the file's text was sent to that provider) — check the values."),
    (rf"^{_X}: a IA não encontrou linhas de comissões verificáveis neste ficheiro\.$",
     r"\1: the AI found no verifiable commission lines in this file."),
    (rf"^{_X}: leitura com IA falhou \({_X}\)\.$", r"\1: AI reading failed (\2)."),
    (rf"^{_X}: ficheiro excede 10 MB e foi ignorado\.$", r"\1: file exceeds 10 MB and was skipped."),
    (rf"^{_X}: tipo de ficheiro não suportado \(use PDF, XLSX ou CSV\); ignorado\.$",
     r"\1: unsupported file type (use PDF, XLSX or CSV); skipped."),
    (rf"^Pedido demasiado grande \(máximo {_X} MB no total, 10 MB por ficheiro\)\.$",
     r"Request too large (maximum \1 MB in total, 10 MB per file)."),
    (rf"^Processamento excedeu {_X}s e foi cancelado\. Tente com menos ficheiros\.$",
     r"Processing exceeded \1 s and was cancelled. Try with fewer files."),
    (rf"^{_X}: tabela de taxas inválida — usadas as taxas por defeito\.$", r"\1: invalid rate table — default rates used."),
]
_COMPILED = [(re.compile(p, re.S), r) for p, r in PATTERNS]
_WORDS = [("período desconhecido", "unknown period"), (" de 20", " from 20"), ("prémio", "premium"),
          ("comissão", "commission")]


def to_en(msg: str) -> str:
    for rx, rep in _COMPILED:
        if rx.match(msg):
            out = rx.sub(rep, msg)
            for a, b in _WORDS:
                out = out.replace(a, b)
            return out
    return msg


def localise(msg: str, lang: str) -> str:
    return msg if lang == "pt" else to_en(msg)
