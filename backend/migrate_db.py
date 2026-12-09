from backend.app import create_app
from backend.extensions import db
from sqlalchemy import text

app = create_app()
with app.app_context():
    try:

        db.session.execute(text("SELECT agent_personality FROM settings LIMIT 1"))
        print("Column 'agent_personality' already exists.")
    except Exception:
        print("Adding 'agent_personality' column to 'settings' table...")
        db.session.execute(text("ALTER TABLE settings ADD COLUMN agent_personality VARCHAR(50) DEFAULT 'generalist'"))
        db.session.commit()
        print("Column added successfully.")
    
    try:
        db.session.execute(text("SELECT notification_prefs FROM settings LIMIT 1"))
        print("Column 'notification_prefs' already exists.")
    except Exception:
        print("Adding 'notification_prefs' column to 'settings' table...")
        db.session.execute(text("ALTER TABLE settings ADD COLUMN notification_prefs TEXT DEFAULT '{}'"))
        db.session.commit()
        print("Column added successfully.")

    security_case_columns = {
        'linked_work_item_number': 'INTEGER',
        'linked_work_item_title': 'VARCHAR(500)',
        'linked_work_item_url': 'VARCHAR(500)',
        'linked_work_item_kind': 'VARCHAR(20)',
    }
    for column, column_type in security_case_columns.items():
        try:
            db.session.execute(text(f'SELECT {column} FROM security_case LIMIT 1'))
            print(f"Column '{column}' already exists on 'security_case'.")
        except Exception:
            db.session.rollback()
            print(f"Adding '{column}' column to 'security_case' table...")
            db.session.execute(text(f'ALTER TABLE security_case ADD COLUMN {column} {column_type}'))
            db.session.commit()
            print("Column added successfully.")

    print("Database migration completed.")
