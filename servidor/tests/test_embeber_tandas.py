"""Los vectores se calculan por tandas y avisan de su avance: un libro de 1.000 trozos ya no es una espera muda."""

from magister.fuentes.embeber import embeber


def test_por_tandas_mismos_vectores_y_avisa():
    textos = [f"trozo número {i} sobre la varianza" for i in range(150)]
    avisos: list[tuple[int, int]] = []
    por_tandas = embeber(textos, "pasaje", al_avanzar=lambda hechos, total: avisos.append((hechos, total)), tanda=64)
    assert por_tandas == embeber(textos, "pasaje")
    assert avisos == [(64, 150), (128, 150), (150, 150)]
