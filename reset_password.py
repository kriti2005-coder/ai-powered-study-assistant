from getpass import getpass

from database import SessionLocal, User
from auth import hash_password

email = "kriti.test@example.com"

new_password = getpass("Enter your new password: ")
confirm_password = getpass("Confirm your new password: ")

if new_password != confirm_password:
    print("Passwords do not match!")
else:
    db = SessionLocal()

    try:
        user = db.query(User).filter(User.email == email).first()

        if not user:
            print("Account not found!")
        else:
            user.password_hash = hash_password(new_password)
            db.commit()
            print("Password updated successfully!")

    finally:
        db.close()
