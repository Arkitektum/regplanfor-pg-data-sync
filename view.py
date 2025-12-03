import time
import traceback
from typing import List
from pg_data_sync import db, utils
from pg_data_sync.models import ExitCode

SCHEMAS = [
    'reguleringsplanforslag_vn1',
    'reguleringsplanforslag_vn2',
    'reguleringsplanforslag_vn3',
    'reguleringsplanforslag_vn4',
    'reguleringsplanforslag_vn5'
]

TABLES = [
    'pblmidlbygganleggomrade_omrade',
    'rbbevaringomrade_omrade',
    'rbfareomrade_omrade',
    'rbformalomrade_omrade',
    'rbfornyelseomrade_omrade',
    'rbrekkefolgeomrade_omrade',
    'rbrestriksjonomrade_omrade',
    'rpangitthensynsone_omrade',
    'rparealformalomrade_omrade',
    'rpbandleggingsone_omrade',
    'rpbestemmelseomrade_omrade',
    'rpdetaljeringsone_omrade',
    'rpfaresone_omrade',
    'rpgjennomforingsone_omrade',
    'rpinfrastruktursone_omrade',
    'rpjuridisklinje_senterlinje',
    'rpjuridiskpunkt_objektposisjon',
    'rppaskrift_tekstplassering',
    'rpregulerthoyde_senterlinje',
    'rpsikringsone_omrade',
    'rpstoysone_omrade'
]


async def create_materialized_views() -> ExitCode:
    print('Creating materialized views...')

    try:
        config = utils.load_config()
        db_name = config.dataset.files[0].db_name
        start = time.time()
        created = 0

        for schema_name in SCHEMAS:
            result = await _create_materialized_view(db_name, schema_name, 'rpomrade_omrade', view_name='rpomrade_omrade_pi_mv', where_clause="WHERE planstatus = '1'")

            if result:
                created += 1

        for schema_name in SCHEMAS:
            result = await _create_materialized_view(db_name, schema_name, 'rpomrade_omrade', where_clause="WHERE planstatus = '2'")

            if result:
                created += 1

        where_clause = """
            WHERE EXISTS (
                SELECT 1
                FROM {0}.rpomrade_omrade_mv AS rpo
                WHERE kommunenummer = rpo.kommunenummer
                    AND planidentifikasjon = rpo.planidentifikasjon 
            )
        """

        for schema_name in SCHEMAS:
            for table_name in TABLES:
                result = await _create_materialized_view(db_name, schema_name, table_name, where_clause=where_clause.format(schema_name))

                if result:
                    created += 1

        for schema_name in SCHEMAS:
            result = await _create_materialized_view_rpjuridisklinje_senterlinje_mvt(db_name, schema_name)

            if result:
                created += 1

        for schema_name in SCHEMAS:
            result = await _create_materialized_view_rppaskrift_tekstplassering_mvt(db_name, schema_name)

            if result:
                created += 1

        print(
            f'{created} materialized views created in {round(time.time() - start, 2)} sec.')
        return ExitCode.SUCCESS
    except Exception:
        err = traceback.format_exc()
        print(err)
        return ExitCode.FAILURE


async def _create_materialized_view(db_name: str, schema_name: str, table_name: str, **kwargs) -> bool:
    where_clause = kwargs.get('where_clause', '')
    view_name = kwargs.get('view_name', f'{table_name}_mv')

    if await db.materialized_view_exists(db_name, schema_name, view_name):
        print(f'Materialized view {view_name} already exists. Skipping...')
        return False

    column_names = await db.get_columns(db_name, schema_name, table_name)
    geom_column_names = await db.get_geom_columns(db_name, schema_name, table_name)
    columns: List[str] = []

    for column_name in column_names:
        if column_name == 'objid':
            columns.append(
                '(row_number() OVER (ORDER BY omradeid ASC))::integer AS objid')
        elif column_name in geom_column_names:
            columns.append(f'ST_CurveToLine({column_name}) AS {column_name}')
        else:
            columns.append(column_name)

    sql = """
        CREATE MATERIALIZED VIEW {0}.{1} AS
        SELECT {2} 
        FROM {3}.{4}
        {5}
    """.format(schema_name, view_name, ', '.join(columns), schema_name, table_name, where_clause)

    return await _execute_query(sql, db_name)


async def _create_materialized_view_rppaskrift_tekstplassering_mvt(db_name: str, schema_name: str) -> bool:
    src_mv_name = 'rppaskrift_tekstplassering_mv'
    mv_name = 'rppaskrift_tekstplassering_mvt_mv'

    column_names = await db.get_mv_columns(db_name, schema_name, src_mv_name)
    geom_column_name = 'tekstplassering'
    columns: List[str] = []

    for column_name in column_names:
        if column_name != geom_column_name:
            columns.append(column_name)

    rotasjon = """
        CASE
            WHEN GeometryType({0}) IN ('LINESTRING', 'MULTILINESTRING')
                THEN round(mod((degrees(ST_Azimuth(ST_PointN({0}, 1), ST_PointN({0}, 2)))::numeric - 90 + 360), 360), 2)::double precision
            WHEN GeometryType({0}) IN ('POINT')
                THEN 0.00::double precision
            ELSE NULL
        END AS rotasjon
    """.format(geom_column_name)

    columns.append(rotasjon)

    sql = """
        CREATE MATERIALIZED VIEW {0}.{1} AS
        SELECT {2}
        FROM {0}.{3}
    """.format(schema_name, mv_name, ', '.join(columns), src_mv_name)

    return await _execute_query(sql, db_name)


async def _create_materialized_view_rpjuridisklinje_senterlinje_mvt(db_name: str, schema_name: str) -> bool:
    mv_name = 'rpjuridisklinje_senterlinje_mv'
    view_name = 'rpjuridisklinje_senterlinje_mvt_mv'

    column_names = await db.get_mv_columns(db_name, schema_name, mv_name)
    geom_column_name = 'senterlinje'
    columns: List[str] = []

    for column_name in column_names:
        if column_name != geom_column_name:
            columns.append(column_name)

    columns1: List[str] = columns.copy()
    columns2: List[str] = columns.copy()
    columns3: List[str] = columns.copy()

    columns1.extend([
        f'ST_StartPoint({geom_column_name}) AS geom',
        f'degrees(ST_Azimuth(ST_PointN({geom_column_name}, 1), ST_PointN({geom_column_name}, 2))) AS peiling',
        "'start'::text AS type"
    ])

    columns2.extend([
        f'ST_EndPoint({geom_column_name}) AS geom',
        f'degrees(ST_Azimuth(ST_PointN({geom_column_name}, (ST_NPoints({geom_column_name}) - 1)), ST_PointN({geom_column_name}, ST_NPoints({geom_column_name})))) AS peiling',
        "'slutt'::text AS type"
    ])

    columns3.extend([
        f'{geom_column_name} AS geom',
        'NULL::double precision AS peiling',
        "'linje'::text AS type"
    ])

    sql = """
        CREATE MATERIALIZED VIEW {0}.{1} AS
        SELECT {2}
        FROM {0}.{5}
        WHERE juridisklinje = '1259'
        UNION ALL
        SELECT {3}
        FROM {0}.{5}
        WHERE juridisklinje = '1259'
        UNION ALL
        SELECT {4}
        FROM {0}.{5}
    """.format(schema_name, view_name, ', '.join(columns1), ', '.join(columns2), ', '.join(columns3), mv_name)

    return await _execute_query(sql, db_name)


async def _execute_query(sql: str, db_name: str) -> bool:
    query = sql.encode('utf-8')

    try:
        async with await db.get_connection(db_name) as conn:
            await conn.set_autocommit(True)

            async with conn.cursor() as cur:
                await cur.execute(query)

        return True
    except Exception as err:
        raise Exception(f'Error creating materialized view: {err}')
