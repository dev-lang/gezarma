"""Un aviso en la campana cuando una actualización cambia un número (los «Avisar:» de NOVEDADES.md)."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app import ajustes, idiomas, models, version
from backend.app.database import run_migrations
from backend.app.services import novedades, semilla

TEXTO = """# Novedades

## 2026.12.25

Avisar: Cambió el total de Finanzas.

- Algo más.

## 2026.12.24.2

- Nada para avisar.

## 2026.12.24

Avisar: Cambió el stock.
"""


@pytest.fixture
def base(tmp_path, monkeypatch):
    """Una base aparte ya usada, y un NOVEDADES.md de mentira."""
    eng = create_engine(f"sqlite:///{tmp_path / 'n.db'}")
    run_migrations(eng)
    db = sessionmaker(bind=eng)()
    ajustes.invalidar_cache()
    assert semilla.sembrar(db) is True and semilla.sembrar(db) is False
    db.add_all([models.Usuario(username="dos", nombre="Dos", email="d@x", rol="administrador", activo=True),
                models.Usuario(username="tec", nombre="Tec", email="t@x", rol="tecnico", activo=True)])
    db.commit()
    archivo = tmp_path / "NOVEDADES.md"
    archivo.write_text(TEXTO, encoding="utf-8")

    def arrancar(actual="2026.12.25", nueva=False):
        monkeypatch.setattr(version, "VERSION", actual)
        novedades.avisar(db, nueva, archivo)
        ajustes.invalidar_cache()
        return [(n.usuario_id, n.titulo, n.mensaje) for n in db.query(models.Notificacion).order_by(models.Notificacion.id)]
    arrancar.db, arrancar.archivo = db, archivo
    yield arrancar
    db.close()
    ajustes.invalidar_cache()


def test_una_base_con_datos_recibe_un_solo_aviso_por_administrador(base):
    admins = [i for i, in base.db.query(models.Usuario.id).filter_by(rol="administrador")]
    avisos = base()
    assert avisos == [(i, "Cambios en esta versión", "Cambió el stock. · Cambió el total de Finanzas.") for i in admins] and len(admins) == 2
    assert base() == avisos                     # al reiniciar, ninguno más


def test_una_base_nueva_no_avisa_nada(base):
    assert base(nueva=True) == [] == base()


def test_solo_lo_posterior_a_lo_ya_avisado(base):
    base("2026.12.24", nueva=True)
    assert base("2026.12.24.2") == []           # una versión sin «Avisar:»
    assert {m for _, _, m in base()} == {"Cambió el total de Finanzas."}
    n = len(base())
    base("2026.12.24")                          # volver a una versión vieja no reinicia la cuenta
    assert len(base()) == n


def test_sin_el_archivo_arranca_igual(base):
    base.archivo.unlink()
    assert base(version.DESCONOCIDA) == []


def test_cada_aviso_esta_traducido():
    for _, texto in [*version.avisos(), ("", novedades.TITULO)]:
        assert " · " not in texto               # tr() lo partiría
        for idioma in ("en", "pt-BR"):
            assert idiomas.tr(texto, idioma) != texto, f"falta en {idioma}: {texto}"


def test_en_su_idioma_aunque_se_junten_versiones(base):
    for idioma in ("en", "pt-BR"):
        juntos = " · ".join(t for _, t in version.avisos() * 2)
        assert not juntos or idiomas.tr(juntos, idioma).count(" · ") == juntos.count(" · ") and idiomas.tr(juntos, idioma) != juntos
