from django.db import migrations


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ('delivery_panel', '0002_fix_userprofile_fk'),
    ]

    operations = [
        migrations.RunSQL(
            sql=[
                "PRAGMA foreign_keys = OFF;",
                "ALTER TABLE delivery_panel_userprofile RENAME TO delivery_panel_userprofile_old;",
                """
                CREATE TABLE delivery_panel_userprofile (
                    id integer NOT NULL PRIMARY KEY AUTOINCREMENT,
                    role varchar(20) NOT NULL,
                    phone varchar(20) NULL,
                    address text NULL,
                    created_at datetime NOT NULL,
                    updated_at datetime NOT NULL,
                    user_id integer NOT NULL UNIQUE
                        REFERENCES anantaapp_user (id)
                        DEFERRABLE INITIALLY DEFERRED
                );
                """,
                """
                INSERT INTO delivery_panel_userprofile
                    (id, role, phone, address, created_at, updated_at, user_id)
                SELECT
                    id, role, phone, address, created_at, updated_at, user_id
                FROM delivery_panel_userprofile_old;
                """,
                "DROP TABLE delivery_panel_userprofile_old;",
                "PRAGMA foreign_keys = ON;",
            ],
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
