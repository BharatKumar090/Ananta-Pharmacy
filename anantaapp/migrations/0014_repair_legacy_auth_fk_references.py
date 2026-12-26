from django.db import migrations


def _repair_sqlite_foreign_keys(apps, schema_editor):
    if schema_editor.connection.vendor != 'sqlite':
        return

    sql_script = """
    PRAGMA foreign_keys=OFF;

    CREATE TABLE IF NOT EXISTS anantaapp_delivery_person_new (
        id integer NOT NULL PRIMARY KEY AUTOINCREMENT,
        dp_name varchar(100) NOT NULL,
        contact_no varchar(15) NOT NULL,
        address text NOT NULL,
        email varchar(254) NOT NULL UNIQUE,
        password varchar(255) NOT NULL,
        is_active bool NOT NULL,
        auth_user_id bigint NULL UNIQUE REFERENCES anantaapp_user (id) DEFERRABLE INITIALLY DEFERRED
    );

    INSERT INTO anantaapp_delivery_person_new (id, dp_name, contact_no, address, email, password, is_active, auth_user_id)
    SELECT
        id,
        dp_name,
        contact_no,
        address,
        email,
        password,
        is_active,
        CASE WHEN auth_user_id IN (SELECT id FROM anantaapp_user) THEN auth_user_id ELSE NULL END
    FROM anantaapp_delivery_person;

    DROP TABLE anantaapp_delivery_person;
    ALTER TABLE anantaapp_delivery_person_new RENAME TO anantaapp_delivery_person;


    CREATE TABLE IF NOT EXISTS anantaapp_order_new (
        id integer NOT NULL PRIMARY KEY AUTOINCREMENT,
        order_date datetime NOT NULL,
        amount decimal NOT NULL,
        delivery_address text NULL,
        delivery_contact_no varchar(15) NULL,
        delivery_date date NULL,
        payment_status varchar(20) NOT NULL,
        dp_id_id bigint NULL REFERENCES anantaapp_delivery_person (id) DEFERRABLE INITIALLY DEFERRED,
        status_id_id bigint NOT NULL REFERENCES anantaapp_order_status (id) DEFERRABLE INITIALLY DEFERRED,
        u_id_id bigint NOT NULL REFERENCES anantaapp_user (id) DEFERRABLE INITIALLY DEFERRED,
        cancel_reason text NULL,
        delivery_user_id bigint NULL REFERENCES anantaapp_user (id) DEFERRABLE INITIALLY DEFERRED,
        status_updated_at datetime NULL,
        courier_name varchar(80) NOT NULL,
        customer_email varchar(254) NOT NULL,
        customer_name varchar(120) NOT NULL,
        estimated_delivery_date date NULL,
        order_uid varchar(24) NULL UNIQUE,
        payment_method varchar(20) NOT NULL,
        tracking_number varchar(64) NOT NULL
    );

    INSERT INTO anantaapp_order_new (
        id, order_date, amount, delivery_address, delivery_contact_no, delivery_date,
        payment_status, dp_id_id, status_id_id, u_id_id, cancel_reason,
        delivery_user_id, status_updated_at, courier_name, customer_email,
        customer_name, estimated_delivery_date, order_uid, payment_method, tracking_number
    )
    SELECT
        id, order_date, amount, delivery_address, delivery_contact_no, delivery_date,
        payment_status, dp_id_id, status_id_id, u_id_id, cancel_reason,
        CASE WHEN delivery_user_id IN (SELECT id FROM anantaapp_user) THEN delivery_user_id ELSE NULL END,
        status_updated_at, courier_name, customer_email,
        customer_name, estimated_delivery_date, order_uid, payment_method, tracking_number
    FROM anantaapp_order;

    DROP TABLE anantaapp_order;
    ALTER TABLE anantaapp_order_new RENAME TO anantaapp_order;

    CREATE INDEX IF NOT EXISTS anantaapp_order_dp_id_id_c8c6f8ad ON anantaapp_order (dp_id_id);
    CREATE INDEX IF NOT EXISTS anantaapp_order_status_id_id_7498d313 ON anantaapp_order (status_id_id);
    CREATE INDEX IF NOT EXISTS anantaapp_order_u_id_id_a0d00cd2 ON anantaapp_order (u_id_id);
    CREATE INDEX IF NOT EXISTS anantaapp_order_delivery_user_id_34f63513 ON anantaapp_order (delivery_user_id);


    CREATE TABLE IF NOT EXISTS django_admin_log_new (
        id integer NOT NULL PRIMARY KEY AUTOINCREMENT,
        object_id text NULL,
        object_repr varchar(200) NOT NULL,
        action_flag smallint unsigned NOT NULL CHECK (action_flag >= 0),
        change_message text NOT NULL,
        content_type_id integer NULL REFERENCES django_content_type (id) DEFERRABLE INITIALLY DEFERRED,
        user_id bigint NOT NULL REFERENCES anantaapp_user (id) DEFERRABLE INITIALLY DEFERRED,
        action_time datetime NOT NULL
    );

    INSERT INTO django_admin_log_new (id, object_id, object_repr, action_flag, change_message, content_type_id, user_id, action_time)
    SELECT
        l.id, l.object_id, l.object_repr, l.action_flag, l.change_message, l.content_type_id, l.user_id, l.action_time
    FROM django_admin_log l
    INNER JOIN anantaapp_user u ON u.id = l.user_id;

    DROP TABLE django_admin_log;
    ALTER TABLE django_admin_log_new RENAME TO django_admin_log;

    CREATE INDEX IF NOT EXISTS django_admin_log_content_type_id_c4bce8eb ON django_admin_log (content_type_id);
    CREATE INDEX IF NOT EXISTS django_admin_log_user_id_c564eba6 ON django_admin_log (user_id);

    PRAGMA foreign_keys=ON;
    """

    with schema_editor.connection.cursor() as cursor:
        cursor.executescript(sql_script)


def _noop_reverse(apps, schema_editor):
    # Non-reversible schema repair.
    pass


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ('anantaapp', '0013_product_stock_and_ordertracking'),
    ]

    operations = [
        migrations.RunPython(_repair_sqlite_foreign_keys, _noop_reverse),
    ]
