"""Otimização de fotos enviadas pelo painel/admin.

Fotos de celular chegam com 2–3 MB e de lado (orientação EXIF). Sem isto, o
cardápio ficaria pesado no 4G. Aqui: corrige a rotação, limita o lado maior
e recomprime. Imagens pequenas passam intactas.
"""

import io
import os

from django.core.files.base import ContentFile
from PIL import Image, ImageOps

LADO_MAXIMO = 1400
LIMITE_SEM_MEXER = 350 * 1024  # fotos pequenas e leves ficam como estão


def otimizar_upload(arquivo):
    """Recebe um arquivo de imagem (UploadedFile/FieldFile). Devolve um
    ContentFile otimizado, ou o próprio arquivo se não precisar mexer."""
    try:
        arquivo.seek(0)
        imagem = Image.open(arquivo)
        imagem.load()
    except Exception:
        arquivo.seek(0)
        return arquivo  # deixa a validação normal do ImageField reclamar

    precisa_girar = imagem.getexif().get(0x0112, 1) not in (1, None)
    precisa_reduzir = max(imagem.size) > LADO_MAXIMO
    pesada = getattr(arquivo, "size", 0) > LIMITE_SEM_MEXER

    if not (precisa_girar or precisa_reduzir or pesada):
        arquivo.seek(0)
        return arquivo

    imagem = ImageOps.exif_transpose(imagem)
    if max(imagem.size) > LADO_MAXIMO:
        imagem.thumbnail((LADO_MAXIMO, LADO_MAXIMO), Image.LANCZOS)

    tem_transparencia = imagem.mode in ("RGBA", "LA") or "transparency" in imagem.info
    buffer = io.BytesIO()
    nome, _ = os.path.splitext(os.path.basename(getattr(arquivo, "name", "foto")))
    if tem_transparencia:
        imagem.convert("RGBA").save(buffer, "PNG", optimize=True)
        extensao = ".png"
    else:
        imagem.convert("RGB").save(buffer, "JPEG", quality=82, optimize=True, progressive=True)
        extensao = ".jpg"
    return ContentFile(buffer.getvalue(), name=nome + extensao)


def otimizar_campo_se_novo(campo):
    """Para ImageField de um model: só mexe em arquivo recém-enviado (ainda
    não gravado em disco). Fotos já salvas (ou vindas do seed) não são
    reprocessadas. Chame antes do `super().save()` do model."""
    if campo and not getattr(campo, "_committed", True):
        otimizado = otimizar_upload(campo.file)
        if otimizado is not campo.file:
            campo.save(otimizado.name, otimizado, save=False)
