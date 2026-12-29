"""Add the global read-only vademecum catalog."""

from alembic import op

revision = "20261122_01"
down_revision = "20261120_01"
branch_labels = None
depends_on = None

TABLES = (
    "vademecum_datasets",
    "vademecum_products",
    "vademecum_product_ingredients",
    "vademecum_monographs",
    "vademecum_product_monographs",
)


def upgrade():
    statements = [
        "\r\n        CREATE TABLE nightingale.vademecum_datasets (\r\n            id uuid PRIMARY KEY,\r\n            source_sha256 text NOT NULL UNIQUE,\r\n            schema_version text NOT NULL,\r\n            registry_cutoff_date date NOT NULL,\r\n            medical_notice text NOT NULL,\r\n            imported_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,\r\n            active boolean NOT NULL DEFAULT false,\r\n            CONSTRAINT ck_vademecum_datasets_uuidv7 CHECK (\r\n                substring(id::text from 15 for 1)='7'\r\n                AND substring(id::text from 20 for 1) IN ('8','9','a','b')\r\n            ),\r\n            CONSTRAINT ck_vademecum_datasets_source_sha256\r\n                CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),\r\n            CONSTRAINT ck_vademecum_datasets_schema_version\r\n                CHECK (schema_version='1.0.0'),\r\n            CONSTRAINT ck_vademecum_datasets_cutoff_finite\r\n                CHECK (isfinite(registry_cutoff_date)),\r\n            CONSTRAINT ck_vademecum_datasets_medical_notice\r\n                CHECK (btrim(medical_notice)<>''),\r\n            CONSTRAINT ck_vademecum_datasets_imported_at_finite\r\n                CHECK (isfinite(imported_at))\r\n        )",
        "\r\n        CREATE UNIQUE INDEX uq_vademecum_datasets_active\r\n            ON nightingale.vademecum_datasets (active) WHERE active",
        "\r\n\r\n        CREATE TABLE nightingale.vademecum_products (\r\n            dataset_id uuid NOT NULL,\r\n            registration_number text NOT NULL,\r\n            name text NOT NULL,\r\n            active_ingredient_text text NOT NULL,\r\n            approved_at timestamptz NOT NULL,\r\n            valid_until timestamptz NOT NULL,\r\n            representative text NOT NULL,\r\n            manufacturer text,\r\n            ingredient_link_status text NOT NULL,\r\n            ingredient_resolution text NOT NULL,\r\n            product_reference jsonb,\r\n            search_text text NOT NULL,\r\n            PRIMARY KEY (dataset_id,registration_number),\r\n            FOREIGN KEY (dataset_id) REFERENCES nightingale.vademecum_datasets(id)\r\n                ON DELETE RESTRICT,\r\n            CONSTRAINT ck_vademecum_products_registration_number\r\n                CHECK (btrim(registration_number)<>''),\r\n            CONSTRAINT ck_vademecum_products_name CHECK (btrim(name)<>''),\r\n            CONSTRAINT ck_vademecum_products_approved_at_finite\r\n                CHECK (isfinite(approved_at)),\r\n            CONSTRAINT ck_vademecum_products_valid_until_finite\r\n                CHECK (isfinite(valid_until)),\r\n            CONSTRAINT ck_vademecum_products_representative\r\n                CHECK (btrim(representative)<>''),\r\n            CONSTRAINT ck_vademecum_products_manufacturer\r\n                CHECK (manufacturer IS NULL OR btrim(manufacturer)<>''),\r\n            CONSTRAINT ck_vademecum_products_ingredient_link_status CHECK (\r\n                ingredient_link_status IN ('complete','unlinked','missing_ingredient',\r\n                'historical_complete','product_reference','inferred_complete',\r\n                'combination_only','historical_partial','inferred_partial','partial')\r\n            ),\r\n            CONSTRAINT ck_vademecum_products_ingredient_resolution CHECK (\r\n                ingredient_resolution IN ('source_text','historical_product_match',\r\n                'unresolved','product_name_inference','product_reference')\r\n            ),\r\n            CONSTRAINT ck_vademecum_products_product_reference_object CHECK (\r\n                product_reference IS NULL OR jsonb_typeof(product_reference)='object'\r\n            )\r\n        )",
        "\r\n        CREATE INDEX ix_vademecum_products_order\r\n            ON nightingale.vademecum_products (dataset_id,name,registration_number)",
        "\r\n\r\n        CREATE TABLE nightingale.vademecum_monographs (\r\n            dataset_id uuid NOT NULL,\r\n            id text NOT NULL,\r\n            name text NOT NULL,\r\n            atc_code text NOT NULL,\r\n            document jsonb NOT NULL,\r\n            search_text text NOT NULL,\r\n            PRIMARY KEY (dataset_id,id),\r\n            FOREIGN KEY (dataset_id) REFERENCES nightingale.vademecum_datasets(id)\r\n                ON DELETE RESTRICT,\r\n            CONSTRAINT ck_vademecum_monographs_monograph_id\r\n                CHECK (id ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),\r\n            CONSTRAINT ck_vademecum_monographs_name CHECK (btrim(name)<>''),\r\n            CONSTRAINT ck_vademecum_monographs_document_object\r\n                CHECK (jsonb_typeof(document)='object')\r\n        )",
        "\r\n        CREATE INDEX ix_vademecum_monographs_order\r\n            ON nightingale.vademecum_monographs (dataset_id,name,id)",
        "\r\n\r\n        CREATE TABLE nightingale.vademecum_product_ingredients (\r\n            dataset_id uuid NOT NULL,\r\n            registration_number text NOT NULL,\r\n            ingredient_id text NOT NULL,\r\n            PRIMARY KEY (dataset_id,registration_number,ingredient_id),\r\n            FOREIGN KEY (dataset_id,registration_number)\r\n                REFERENCES nightingale.vademecum_products(dataset_id,registration_number)\r\n                ON DELETE RESTRICT,\r\n            CONSTRAINT ck_vademecum_product_ingredients_ingredient_id\r\n                CHECK (btrim(ingredient_id)<>'')\r\n        )",
        "\r\n        CREATE INDEX ix_vademecum_product_ingredients_inverse\r\n            ON nightingale.vademecum_product_ingredients\r\n            (dataset_id,ingredient_id,registration_number)",
        "\r\n\r\n        CREATE TABLE nightingale.vademecum_product_monographs (\r\n            dataset_id uuid NOT NULL,\r\n            registration_number text NOT NULL,\r\n            monograph_id text NOT NULL,\r\n            combination boolean NOT NULL,\r\n            PRIMARY KEY (dataset_id,registration_number,monograph_id),\r\n            FOREIGN KEY (dataset_id,registration_number)\r\n                REFERENCES nightingale.vademecum_products(dataset_id,registration_number)\r\n                ON DELETE RESTRICT,\r\n            FOREIGN KEY (dataset_id,monograph_id)\r\n                REFERENCES nightingale.vademecum_monographs(dataset_id,id)\r\n                ON DELETE RESTRICT\r\n        )",
        "\r\n        CREATE INDEX ix_vademecum_product_monographs_inverse\r\n            ON nightingale.vademecum_product_monographs\r\n            (dataset_id,monograph_id,registration_number)\r\n    ",
    ]
    for statement in statements:
        if statement.strip():
            op.execute(statement)

    for table in TABLES:
        op.execute(f"GRANT SELECT ON nightingale.{table} TO nightingale_runtime")


def downgrade():
    for table in TABLES:
        op.execute(f"REVOKE SELECT ON nightingale.{table} FROM nightingale_runtime")
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE nightingale.{table}")
