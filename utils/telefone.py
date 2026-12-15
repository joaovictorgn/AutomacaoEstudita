"""
Telefone do login: países com o código de discagem (DDI) e a formatação do número enquanto é digitado.

O número é guardado e enviado ao Telegram no formato internacional, só com dígitos: "+5511999999999".
"""
import re

PADRAO = "BR"

# (sigla, nome, DDI). O Brasil vem primeiro na lista; os outros, em ordem alfabética.
PAISES = [
    ("BR", "Brasil", "55"),
    ("ZA", "África do Sul", "27"),
    ("AL", "Albânia", "355"),
    ("DE", "Alemanha", "49"),
    ("AD", "Andorra", "376"),
    ("AO", "Angola", "244"),
    ("SA", "Arábia Saudita", "966"),
    ("DZ", "Argélia", "213"),
    ("AR", "Argentina", "54"),
    ("AM", "Armênia", "374"),
    ("AU", "Austrália", "61"),
    ("AT", "Áustria", "43"),
    ("AZ", "Azerbaijão", "994"),
    ("BD", "Bangladesh", "880"),
    ("BE", "Bélgica", "32"),
    ("BY", "Belarus", "375"),
    ("BO", "Bolívia", "591"),
    ("BA", "Bósnia e Herzegovina", "387"),
    ("BG", "Bulgária", "359"),
    ("CV", "Cabo Verde", "238"),
    ("KH", "Camboja", "855"),
    ("CA", "Canadá", "1"),
    ("QA", "Catar", "974"),
    ("KZ", "Cazaquistão", "7"),
    ("CL", "Chile", "56"),
    ("CN", "China", "86"),
    ("CY", "Chipre", "357"),
    ("CO", "Colômbia", "57"),
    ("KR", "Coreia do Sul", "82"),
    ("CR", "Costa Rica", "506"),
    ("HR", "Croácia", "385"),
    ("CU", "Cuba", "53"),
    ("DK", "Dinamarca", "45"),
    ("EG", "Egito", "20"),
    ("SV", "El Salvador", "503"),
    ("AE", "Emirados Árabes Unidos", "971"),
    ("EC", "Equador", "593"),
    ("SK", "Eslováquia", "421"),
    ("SI", "Eslovênia", "386"),
    ("ES", "Espanha", "34"),
    ("US", "Estados Unidos", "1"),
    ("EE", "Estônia", "372"),
    ("ET", "Etiópia", "251"),
    ("PH", "Filipinas", "63"),
    ("FI", "Finlândia", "358"),
    ("FR", "França", "33"),
    ("GH", "Gana", "233"),
    ("GE", "Geórgia", "995"),
    ("GR", "Grécia", "30"),
    ("GT", "Guatemala", "502"),
    ("GY", "Guiana", "592"),
    ("GF", "Guiana Francesa", "594"),
    ("GW", "Guiné-Bissau", "245"),
    ("HT", "Haiti", "509"),
    ("NL", "Holanda (Países Baixos)", "31"),
    ("HN", "Honduras", "504"),
    ("HK", "Hong Kong", "852"),
    ("HU", "Hungria", "36"),
    ("IN", "Índia", "91"),
    ("ID", "Indonésia", "62"),
    ("IR", "Irã", "98"),
    ("IQ", "Iraque", "964"),
    ("IE", "Irlanda", "353"),
    ("IS", "Islândia", "354"),
    ("IL", "Israel", "972"),
    ("IT", "Itália", "39"),
    ("JM", "Jamaica", "1"),
    ("JP", "Japão", "81"),
    ("JO", "Jordânia", "962"),
    ("KW", "Kuwait", "965"),
    ("LV", "Letônia", "371"),
    ("LB", "Líbano", "961"),
    ("LT", "Lituânia", "370"),
    ("LU", "Luxemburgo", "352"),
    ("MO", "Macau", "853"),
    ("MY", "Malásia", "60"),
    ("MT", "Malta", "356"),
    ("MA", "Marrocos", "212"),
    ("MX", "México", "52"),
    ("MZ", "Moçambique", "258"),
    ("MD", "Moldávia", "373"),
    ("MC", "Mônaco", "377"),
    ("ME", "Montenegro", "382"),
    ("NI", "Nicarágua", "505"),
    ("NG", "Nigéria", "234"),
    ("NO", "Noruega", "47"),
    ("NZ", "Nova Zelândia", "64"),
    ("PA", "Panamá", "507"),
    ("PK", "Paquistão", "92"),
    ("PY", "Paraguai", "595"),
    ("PE", "Peru", "51"),
    ("PL", "Polônia", "48"),
    ("PR", "Porto Rico", "1"),
    ("PT", "Portugal", "351"),
    ("KE", "Quênia", "254"),
    ("GB", "Reino Unido", "44"),
    ("CZ", "República Tcheca", "420"),
    ("DO", "República Dominicana", "1"),
    ("RO", "Romênia", "40"),
    ("RU", "Rússia", "7"),
    ("ST", "São Tomé e Príncipe", "239"),
    ("SN", "Senegal", "221"),
    ("RS", "Sérvia", "381"),
    ("SG", "Singapura", "65"),
    ("SE", "Suécia", "46"),
    ("CH", "Suíça", "41"),
    ("SR", "Suriname", "597"),
    ("TH", "Tailândia", "66"),
    ("TW", "Taiwan", "886"),
    ("TL", "Timor-Leste", "670"),
    ("TT", "Trinidad e Tobago", "1"),
    ("TN", "Tunísia", "216"),
    ("TR", "Turquia", "90"),
    ("UA", "Ucrânia", "380"),
    ("UY", "Uruguai", "598"),
    ("VE", "Venezuela", "58"),
    ("VN", "Vietnã", "84"),
]

_POR_SIGLA = {sigla: (nome, ddi) for sigla, nome, ddi in PAISES}
# Quando vários países usam o mesmo DDI, um número salvo é atribuído a este
_PREFERIDO = {"1": "US", "7": "RU"}
_NANP = {"US", "CA", "PR", "DO", "JM", "TT"}  # países do +1: (000) 000-0000


def ddi(sigla):
    return _POR_SIGLA[sigla][1]


def maximo_digitos(sigla):
    """Quantos dígitos o número pode ter, sem o DDI"""
    if sigla == "BR":
        return 11
    if sigla in _NANP:
        return 10
    return 15 - len(ddi(sigla))  # limite internacional


def minimo_digitos(sigla):
    if sigla == "BR":
        return 10
    if sigla in _NANP:
        return 10
    return 4


def formatar_nacional(sigla, digitos):
    """Formata o número (sem o DDI) enquanto é digitado. Ex.: Brasil, "11999999999" -> "(11) 99999-9999"."""
    digitos = re.sub(r"\D", "", digitos)[:maximo_digitos(sigla)]
    if sigla == "BR":
        if len(digitos) <= 2:
            return f"({digitos}" if digitos else ""
        ddd, resto = digitos[:2], digitos[2:]
        corte = 5 if len(resto) > 8 else 4  # celular tem 9 dígitos depois do DDD; fixo, 8
        if len(resto) <= corte:
            return f"({ddd}) {resto}"
        return f"({ddd}) {resto[:corte]}-{resto[corte:]}"
    if sigla in _NANP:
        if len(digitos) <= 3:
            return f"({digitos}" if digitos else ""
        if len(digitos) <= 6:
            return f"({digitos[:3]}) {digitos[3:]}"
        return f"({digitos[:3]}) {digitos[3:6]}-{digitos[6:]}"
    if sigla == "PT":
        return " ".join(digitos[i:i + 3] for i in range(0, len(digitos), 3))
    return digitos


def internacional(sigla, digitos):
    """"+5511999999999": o formato que vai para o Telegram e para o login.txt"""
    return f"+{ddi(sigla)}{re.sub(r'[^0-9]', '', digitos)}"


def separar(numero, padrao=PADRAO):
    """"+5511999999999" -> ("BR", "11999999999"). Usa o DDI mais longo que combinar.
    Sem DDI reconhecível, devolve "padrao" (Brasil, se não for informado)."""
    digitos = re.sub(r"\D", "", numero or "")
    for tamanho in (3, 2, 1):
        codigo = digitos[:tamanho]
        siglas = [s for s, _, d in PAISES if d == codigo]
        if siglas and len(digitos) > tamanho:
            sigla = _PREFERIDO.get(codigo, siglas[0])
            return sigla, digitos[tamanho:]
    return padrao, digitos


def formatar(numero):
    """Para mostrar: "+5511999999999" -> "+55 (11) 99999-9999" """
    digitos = re.sub(r"\D", "", numero or "")
    if not digitos:
        return ""
    sigla, nacional = separar(digitos)
    return f"+{ddi(sigla)} {formatar_nacional(sigla, nacional)}".strip()
