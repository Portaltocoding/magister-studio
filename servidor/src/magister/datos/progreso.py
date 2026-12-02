"""Lo que llevas flojo y lo que dominas, sacado de tus intentos: las consultas que usan el tutor (`flujo/comun.py`) y el
asesor (`ver_progreso`). Solo leen."""

from sqlalchemy import text

from magister.datos.sesion import nueva_sesion


async def conceptos_flojos(n: int = 6) -> list[str]:
    """Los conceptos con un fallo o un parcial en su último intento (de los planes aceptados), los más recientes primero."""
    async with nueva_sesion() as s:
        filas = (await s.execute(text(
            "select c.nombre from (select distinct on (plan_id, concepto_id) plan_id, concepto_id, "
            "coalesce(nota_usuario, nota_corrector) as nota, momento from intentos "
            "order by plan_id, concepto_id, momento desc) u join conceptos c on c.plan_id = u.plan_id and c.id = u.concepto_id "
            "join planes p on p.id = u.plan_id and p.estado = 'aceptado' where u.nota in ('fallo', 'parcial') "
            "order by u.momento desc limit :n"), {"n": n})).all()
    return [f[0] for f in filas]


async def conceptos_dominados(n: int = 8) -> list[str]:
    """Conceptos cuyos dos últimos repasos espaciados fueron «bien» o «perfecta»."""
    async with nueva_sesion() as s:
        filas = (await s.execute(text(
            "select c.nombre from (select plan_id, concepto_id, coalesce(nota_usuario, nota_corrector) as nota, "
            "row_number() over (partition by plan_id, concepto_id order by momento desc) as k from intentos where tipo = 'espaciado') u "
            "join conceptos c on c.plan_id = u.plan_id and c.id = u.concepto_id join planes p on p.id = u.plan_id and p.estado = 'aceptado' "
            "where u.k <= 2 group by c.nombre having count(*) = 2 and bool_and(u.nota in ('bien', 'perfecta')) limit :n"), {"n": n})).all()
    return [f[0] for f in filas]
