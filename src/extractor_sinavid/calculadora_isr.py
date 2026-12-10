# -*- coding: utf-8 -*-
"""Calculadora de ISR de sueldos, para pruebas. Python 3.10+.

Cobertura: mensual 2014-2026; diaria, semanal, decenal, quincenal y
anual 2026. No requiere dependencias ni acceso a Internet.

Tarifas: Anexo 8 RMF 2014, 2018, 2021, 2023 y 2026.
DOF 2014: https://www.dof.gob.mx/nota_detalle.php?codigo=5328810&fecha=03/01/2014
DOF 2018: https://dof.gob.mx/nota_detalle_popup.php?codigo=5509529
2021: https://idconline.mx/fiscal-contable/2021/01/11/tarifa-mensual-de-isr-2021
2023: https://idconline.mx/fiscal-contable/2023/01/02/tarifa-mensual-de-isr-2023
DOF 2026: https://dof.gob.mx/nota_detalle_popup.php?codigo=5777219
Subsidio: DOF 01/05/2024, 31/12/2024, 31/12/2025.
https://dof.gob.mx/nota_detalle.php?codigo=5725287&fecha=01/05/2024
https://www.dof.gob.mx/nota_detalle.php?codigo=5746529&fecha=31/12/2024
https://sidof.segob.gob.mx/notas/docFuente/5777649
UMA: INEGI 2024-2026 (valores mensuales).
https://www.dof.gob.mx/nota_detalle.php?codigo=5746930&fecha=10/01/2025
https://www.dof.gob.mx/nota_detalle.php?codigo=5778072&fecha=09/01/2026

No es un sistema integral de nomina: no calcula exenciones, cuotas de
seguridad social, excepcion de salario minimo, ajustes mensuales/anuales,
retenciones previas ni pagos de varios meses. Las pruebas verifican el
motor, no certifican su cumplimiento fiscal ni equivalencia con el sitio.
"""

from __future__ import annotations

import argparse
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import unittest

D = Decimal
CENTAVO = D('0.01')
CERO = D('0.00')
TASAS = tuple(map(D, '1.92 6.40 10.88 16.00 17.92 21.36 23.52 30.00 32.00 34.00 35.00'.split()))

# Cada tabla contiene limite inferior y cuota fija por renglon.
# El limite superior es el siguiente inferior menos un centavo.
# El ultimo renglon no tiene limite superior.
def tabla(limites: str, cuotas: str) -> tuple[tuple[Decimal, Decimal, Decimal], ...]:
    filas = tuple(zip(map(D, limites.split()), map(D, cuotas.split()), TASAS, strict=True))
    if len(filas) != 11 or filas[0][0] != CENTAVO or any(a[0] >= b[0] for a, b in zip(filas, filas[1:])):
        raise ValueError('Tabla fiscal invalida')
    return filas


MENSUAL = {
    2014: tabla('0.01 496.08 4210.42 7399.43 8601.51 10298.36 20770.30 32736.84 62500.01 83333.34 250000.01',
                '0 9.52 247.24 594.21 786.54 1090.61 3327.42 6141.95 15070.90 21737.57 78404.23'),
    2018: tabla('0.01 578.53 4910.19 8629.21 10031.08 12009.95 24222.32 38177.70 72887.51 97183.34 291550.01',
                '0 11.11 288.33 692.96 917.26 1271.87 3880.44 7162.74 17575.69 25350.35 91435.02'),
    2021: tabla('0.01 644.59 5470.93 9614.67 11176.63 13381.48 26988.51 42537.59 81211.26 108281.68 324845.02',
                '0 12.38 321.26 772.10 1022.01 1417.12 4323.58 7980.73 19582.83 28245.36 101876.90'),
    2023: tabla('0.01 746.05 6332.06 11128.02 12935.83 15487.72 31236.50 49233.01 93993.91 125325.21 375975.62',
                '0 14.32 371.83 893.63 1182.88 1640.18 5004.12 9236.89 22665.17 32691.18 117912.32'),
    2026: tabla('0.01 844.60 7168.52 12598.03 14644.65 17533.65 35362.84 55736.69 106410.51 141880.67 425642.00',
                '0 16.22 420.95 1011.68 1339.14 1856.84 5665.16 10457.09 25659.23 37009.69 133488.54'),
}

TARIFAS_2026 = {
    'MENSUAL': MENSUAL[2026],
    'DIARIA': tabla('0.01 27.79 235.82 414.42 481.74 576.77 1163.26 1833.45 3500.36 4667.14 14001.39',
                    '0 0.53 13.85 33.28 44.05 61.08 186.35 343.98 844.05 1217.42 4391.07'),
    'SEMANAL': tabla('0.01 194.47 1650.68 2900.88 3372.12 4037.33 8142.76 12834.09 24502.46 32669.92 98009.67',
                     '0 3.71 96.95 232.96 308.35 427.56 1304.45 2407.86 5908.35 8521.94 30737.49'),
    'DECENAL': tabla('0.01 277.81 2358.11 4144.11 4817.31 5767.61 11632.51 18334.41 35003.51 46671.31 140013.81',
                     '0 5.30 138.50 332.80 440.50 610.80 1863.50 3439.80 8440.50 12174.20 43910.70'),
    'QUINCENAL': tabla('0.01 416.71 3537.16 6216.16 7225.96 8651.41 17448.76 27501.61 52505.26 70006.96 210020.71',
                       '0 7.95 207.75 499.20 660.75 916.20 2795.25 5159.70 12660.75 18261.30 65866.05'),
    'ANUAL': tabla('0.01 10135.12 86022.12 151176.20 175735.67 210403.70 424353.98 668840.15 1276925.99 1702567.98 5107703.93',
                   '0 194.59 5051.37 12140.13 16069.64 22282.14 67981.92 125485.07 307910.81 444116.23 1601862.46'),
}

DIAS_PERIODO = {'SEMANAL': 7, 'DECENAL': 10, 'QUINCENAL': 15}
PERIODOS = tuple(TARIFAS_2026)
# Tabla historica mensual: limites superiores y subsidios, sin los
# decimales espurios detectados en el JavaScript proporcionado.
SUBSIDIO_HISTORICO = tuple(zip(
    map(D, '1768.96 2653.38 3472.84 3537.87 4446.15 4717.18 5335.42 6224.67 7113.90 7382.33'.split()),
    map(D, '407.02 406.83 406.62 392.77 382.46 354.23 324.87 294.63 253.54 217.61'.split()),
    strict=True,
))


def redondear(valor: Decimal) -> Decimal:
    return valor.quantize(CENTAVO, rounding=ROUND_HALF_UP)


def importe(valor: Decimal | str | int | float) -> Decimal:
    """Convierte un importe no negativo, finito y con precision de centavos."""
    try:
        numero = D(str(valor))
        if not numero.is_finite() or numero < 0:
            raise ValueError('El importe debe ser finito y no negativo.')
        if numero != redondear(numero):
            raise ValueError('El importe debe tener como maximo dos decimales.')
        return redondear(numero)
    except (InvalidOperation, TypeError) as error:
        raise ValueError('Importe invalido; usa un numero sin separadores de miles.') from error


def obtener_tarifa(anio: int, periodo: str):
    if not 2014 <= anio <= 2026:
        raise ValueError('Anio fuera de cobertura: 2014-2026.')
    if periodo == 'MENSUAL':
        return MENSUAL[max(a for a in MENSUAL if a <= anio)]
    if anio == 2026 and periodo in TARIFAS_2026:
        return TARIFAS_2026[periodo]
    raise ValueError('Periodo no disponible para ese anio. Antes de 2026 solo mensual.')


def reglas_subsidio(fecha: date) -> tuple[Decimal, Decimal, Decimal]:
    """Devuelve UMA mensual, tasa en decimal y tope mensual del decreto."""
    if fecha.year == 2024 and fecha.month >= 5:
        return D('3300.53'), D('0.1182'), D('9081.00')
    if fecha.year == 2025:
        if fecha.month == 1:
            return D('3300.53'), D('0.1439'), D('10171.00')
        return D('3439.46'), D('0.1380'), D('10171.00')
    if fecha.year == 2026:
        if fecha.month == 1:
            return D('3439.46'), D('0.1559'), D('11492.66')
        # Se usa la formula del decreto, no el monto de sus considerandos.
        # 3566.22 x 15.02% = 535.646244 (535.65 al centavo).
        return D('3566.22'), D('0.1502'), D('11492.66')
    raise ValueError('La fecha corresponde al esquema historico.')


def calcular_isr(
    ingreso: Decimal | str | int | float,
    fecha: date,
    periodo: str = 'MENSUAL',
    *,
    dias: int = 1,
    ingreso_mensual: Decimal | str | int | float | None = None,
    subsidio_previo: Decimal | str | int | float = 0,
    aplicar_subsidio: bool = True,
) -> dict:
    """Ingreso gravable del periodo, excepto DIARIA: salario por dia.

    Para un periodo menor al mes, ingreso_mensual es el ingreso gravable
    total de ese mes (si se omite, se estima a 30.4 dias). subsidio_previo
    es el subsidio ya aplicado en el mismo mes. Los calculos de periodos
    cortos son estimaciones independientes, no un cierre de nomina.
    """
    if not isinstance(fecha, date):
        raise ValueError('fecha debe ser una fecha de pago (datetime.date).')
    periodo = periodo.strip().upper()
    if periodo not in PERIODOS:
        raise ValueError('Periodo no reconocido.')
    filas = obtener_tarifa(fecha.year, periodo)
    base = importe(ingreso)
    previo = importe(subsidio_previo)
    mensual_real = importe(ingreso_mensual) if ingreso_mensual is not None else None
    if not isinstance(dias, int) or isinstance(dias, bool) or not 1 <= dias <= 31:
        raise ValueError('dias debe ser un entero entre 1 y 31.')
    if periodo != 'DIARIA' and dias != 1:
        raise ValueError('dias solo se usa con la tarifa DIARIA.')
    corto = periodo in DIAS_PERIODO or periodo == 'DIARIA'
    if not corto and (mensual_real is not None or previo != 0):
        raise ValueError('ingreso_mensual y subsidio_previo son para periodos cortos.')
    factor = dias if periodo == 'DIARIA' else 1
    dias_pago = dias if periodo == 'DIARIA' else DIAS_PERIODO.get(periodo, 0)
    total = base * factor
    if mensual_real is not None and mensual_real < total:
        raise ValueError('El ingreso mensual no puede ser menor al pago calculado.')

    if base == 0:
        inferior, superior, fija, tasa = CERO, filas[1][0] - CENTAVO, CERO, TASAS[0]
    else:
        indice = max(i for i, fila in enumerate(filas) if fila[0] <= base)
        inferior, fija, tasa = filas[indice]
        superior = filas[indice + 1][0] - CENTAVO if indice + 1 < len(filas) else None
    inferior *= factor
    superior = superior * factor if superior is not None else None
    fija *= factor
    excedente = total - inferior
    marginal = redondear(excedente * tasa / 100)
    isr_previo = redondear(fija + marginal)

    subsidio = CERO
    entregar = CERO
    notas = []
    regimen = 'SIN_SUBSIDIO'
    mensual_evaluado = None
    tope = None
    if periodo == 'ANUAL':
        notas.append('ISR anual causado antes de acreditamientos; no es retencion ni saldo anual definitivo.')
    elif aplicar_subsidio and total > 0:
        if fecha < date(2024, 5, 1):
            regimen = 'HISTORICO'
            subsidio = next((monto for limite, monto in SUBSIDIO_HISTORICO if total <= limite), CERO)
            entregar = max(CERO, subsidio - isr_previo)
        else:
            regimen = 'UMA'
            uma, porcentaje, tope = reglas_subsidio(fecha)
            subsidio_mensual = uma * porcentaje
            if corto:
                mensual_evaluado = mensual_real if mensual_real is not None else redondear(total * D('30.4') / dias_pago)
                if mensual_real is None:
                    notas.append('Subsidio estimado: se proyecto el ingreso mensual a 30.4 dias. Verificar el ingreso real del mes.')
                notas.append('Periodo corto: no sustituye el ajuste mensual; informar el subsidio aplicado previamente.')
                cuota = redondear(subsidio_mensual / D('30.4') * dias_pago)
                disponible = max(CERO, redondear(subsidio_mensual) - previo)
                cuota = min(cuota, disponible)
            else:
                mensual_evaluado = total
                cuota = redondear(subsidio_mensual)
            if mensual_evaluado <= tope:
                subsidio = cuota
            # En el nuevo esquema no se entrega el excedente en efectivo.
    acreditado = min(isr_previo, subsidio)
    isr_resultante = redondear(isr_previo - acreditado)
    return {
        'fecha': fecha.isoformat(), 'periodo': periodo,
        'dias': dias_pago or None,
        'ingreso_gravable': total, 'limite_inferior': inferior,
        'limite_superior': superior, 'excedente': excedente,
        'porcentaje': tasa, 'impuesto_marginal': marginal,
        'cuota_fija': fija, 'isr_previo': isr_previo,
        'regimen_subsidio': regimen, 'subsidio_calculado': subsidio,
        'subsidio_acreditado': acreditado, 'subsidio_entregar': entregar,
        'ingreso_mensual_evaluado': mensual_evaluado, 'tope_subsidio_mensual': tope,
        'isr_resultante': isr_resultante,
        'isr_retener': None if periodo == 'ANUAL' else isr_resultante,
        'neto_solo_isr': None if periodo == 'ANUAL' else redondear(total - isr_resultante + entregar),
        'notas': notas,
    }


def mostrar(resultado: dict) -> None:
    print('\n' + '=' * 58)
    print(f"ISR | {resultado['fecha']} | {resultado['periodo']}")
    print('=' * 58)
    etiquetas = (
        ('Ingreso gravable', 'ingreso_gravable'), ('Limite inferior', 'limite_inferior'),
        ('Limite superior', 'limite_superior'), ('Excedente', 'excedente'),
        ('Impuesto marginal', 'impuesto_marginal'), ('Cuota fija', 'cuota_fija'),
        ('ISR previo', 'isr_previo'), ('Subsidio calculado', 'subsidio_calculado'),
        ('Subsidio acreditado', 'subsidio_acreditado'), ('Subsidio a entregar', 'subsidio_entregar'),
        ('ISR resultante', 'isr_resultante'), ('Neto (solo ISR)', 'neto_solo_isr'),
    )
    print(f"Tasa marginal: {resultado['porcentaje']:.2f}%")
    print(f"Regimen de subsidio: {resultado['regimen_subsidio']}")
    for etiqueta, clave in etiquetas:
        valor = resultado[clave]
        texto = f'$ {valor:,.2f}' if valor is not None else ('Sin limite' if clave == 'limite_superior' else 'No aplica')
        print(f'{etiqueta:30} {texto:>24}')
    for nota in resultado['notas']:
        print('Nota:', nota)
    print('=' * 58)


class PruebasISR(unittest.TestCase):
    def test_mensual_2026(self):
        r = calcular_isr('30000', date(2026, 12, 1))
        self.assertEqual(r['isr_retener'], D('4519.65'))
        self.assertEqual(r['neto_solo_isr'], D('25480.35'))

    def test_quincenal_2026(self):
        r = calcular_isr('15000', date(2026, 12, 1), 'QUINCENAL')
        self.assertEqual(r['isr_retener'], D('2272.26'))

    def test_subsidio_2026(self):
        r = calcular_isr('10000', date(2026, 2, 1))
        self.assertEqual(r['subsidio_calculado'], D('535.65'))
        self.assertEqual(r['isr_retener'], D('193.37'))

    def test_enero_2026(self):
        r = calcular_isr('10000', date(2026, 1, 1))
        self.assertEqual(r['subsidio_calculado'], redondear(D('3439.46') * D('0.1559')))

    def test_subsidio_no_entregado(self):
        r = calcular_isr('1000', date(2026, 3, 1))
        self.assertEqual(r['isr_retener'], CERO)
        self.assertEqual(r['subsidio_entregar'], CERO)
        self.assertEqual(r['neto_solo_isr'], D('1000'))

    def test_transicion_2024(self):
        anterior = calcular_isr('3000', date(2024, 4, 30))
        nuevo = calcular_isr('3000', date(2024, 5, 1))
        self.assertEqual(anterior['subsidio_calculado'], D('406.62'))
        self.assertGreater(anterior['subsidio_entregar'], CERO)
        self.assertEqual(nuevo['subsidio_entregar'], CERO)

    def test_diario_sin_duplicar_dias(self):
        r = calcular_isr('500', date(2026, 12, 1), 'DIARIA', dias=15)
        self.assertEqual(r['ingreso_gravable'], D('7500'))
        self.assertEqual(r['isr_previo'], D('709.83'))

    def test_tope_mensual_real(self):
        fecha = date(2026, 3, 1)
        r = calcular_isr('4000', fecha, 'QUINCENAL', ingreso_mensual='12000')
        self.assertEqual(r['subsidio_calculado'], CERO)
        r = calcular_isr('4000', fecha, 'QUINCENAL', ingreso_mensual='8000', subsidio_previo='500')
        self.assertEqual(r['subsidio_calculado'], D('35.65'))

    def test_limites(self):
        fecha = date(2026, 3, 1)
        for nombre, filas in TARIFAS_2026.items():
            for inferior, fija, _ in filas:
                with self.subTest(periodo=nombre, limite=inferior):
                    r = calcular_isr(inferior, fecha, nombre, aplicar_subsidio=False)
                    self.assertEqual(r['isr_previo'], redondear(fija))
        self.assertEqual(calcular_isr('11492.66', fecha)['subsidio_calculado'], D('535.65'))
        self.assertEqual(calcular_isr('11492.67', fecha)['subsidio_calculado'], CERO)

    def test_historico(self):
        for anio in range(2014, 2027):
            self.assertGreater(calcular_isr('30000', date(anio, 12, 1))['isr_previo'], 0)

    def test_anual(self):
        r = calcular_isr('360000', date(2026, 12, 31), 'ANUAL')
        self.assertIsNone(r['isr_retener'])
        self.assertEqual(r['subsidio_calculado'], CERO)

    def test_entradas_invalidas(self):
        for valor in ('NaN', 'Infinity', '-1', 'abc', '1.001'):
            with self.assertRaises(ValueError):
                calcular_isr(valor, date(2026, 12, 1))
        with self.assertRaises(ValueError):
            calcular_isr('1000', date(2025, 12, 1), 'QUINCENAL')
        with self.assertRaises(ValueError):
            calcular_isr('1000', date(2027, 12, 1))
        self.assertEqual(calcular_isr(0, date(2026, 12, 1))['isr_retener'], CERO)


def main() -> None:
    parser = argparse.ArgumentParser(description='Calculadora de ISR para pruebas')
    parser.add_argument('--test', action='store_true', help='Ejecuta las pruebas incorporadas')
    parser.add_argument('--fecha', type=date.fromisoformat, help='Fecha de pago AAAA-MM-DD')
    parser.add_argument('--periodo', type=str.upper, choices=PERIODOS, default='MENSUAL')
    parser.add_argument('--ingreso', help='Ingreso gravable; para DIARIA, salario por dia')
    parser.add_argument('--dias', type=int, default=1, help='Dias para tarifa diaria')
    parser.add_argument('--ingreso-mensual', help='Ingreso mensual real (periodos cortos)')
    parser.add_argument('--subsidio-previo', default='0', help='Subsidio ya aplicado en el mes')
    parser.add_argument('--sin-subsidio', action='store_true')
    args = parser.parse_args()
    if args.test:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(PruebasISR)
        resultado = unittest.TextTestRunner(verbosity=2).run(suite)
        raise SystemExit(0 if resultado.wasSuccessful() else 1)
    if args.ingreso is not None:
        if args.fecha is None:
            parser.error('--fecha es obligatoria si se indica --ingreso')
        try:
            mostrar(calcular_isr(args.ingreso, args.fecha, args.periodo, dias=args.dias,
                                 ingreso_mensual=args.ingreso_mensual,
                                 subsidio_previo=args.subsidio_previo,
                                 aplicar_subsidio=not args.sin_subsidio))
        except ValueError as error:
            parser.error(str(error))
        return
    print('Calculadora ISR | modo interactivo | escribe salir para terminar')
    while True:
        try:
            fecha_texto = input('Fecha de pago AAAA-MM-DD [2026-12-01]: ').strip()
            if fecha_texto.lower() == 'salir':
                break
            fecha = date.fromisoformat(fecha_texto or '2026-12-01')
            opciones = PERIODOS if fecha.year == 2026 else ('MENSUAL',)
            print('Periodos:', ', '.join(opciones))
            periodo = input('Periodo [MENSUAL]: ').strip().upper() or 'MENSUAL'
            ingreso = input('Salario diario: ' if periodo == 'DIARIA' else 'Ingreso gravable del periodo: ').strip()
            dias = int(input('Numero de dias [1]: ').strip() or '1') if periodo == 'DIARIA' else 1
            mensual = None
            previo = '0'
            if periodo in DIAS_PERIODO or periodo == 'DIARIA':
                mensual = input('Ingreso gravable mensual real (Enter para estimar): ').strip() or None
                previo = input('Subsidio ya aplicado en el mes [0]: ').strip() or '0'
            mostrar(calcular_isr(ingreso, fecha, periodo, dias=dias,
                                 ingreso_mensual=mensual, subsidio_previo=previo))
        except ValueError as error:
            print('Error:', error)
        except (EOFError, KeyboardInterrupt):
            print('\nFin.')
            break


if __name__ == '__main__':
    main()
