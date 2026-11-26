import os
from dotenv import load_dotenv

load_dotenv()

class Config:

    # Secret key untuk session Flask
    SECRET_KEY = os.environ.get("SECRET_KEY", "logistik-barang")

    # Konfigurasi Database MySQL (variabel bawaan Railway)
    MYSQL_HOST = os.environ.get("MYSQLHOST", "localhost")
    MYSQL_PORT = int(os.environ.get("MYSQLPORT", "3306"))
    MYSQL_USER = os.environ.get("MYSQLUSER", "root")
    MYSQL_PASSWORD = os.environ.get("MYSQLPASSWORD", "")
    MYSQL_DATABASE = os.environ.get("MYSQLDATABASE", "db_logistik_barang_azkaaa")

    @staticmethod
    def get_db_config():
        """Mengembalikan konfigurasi database dalam bentuk dict untuk mysql.connector"""
        return {
            "host": Config.MYSQL_HOST,
            "port": Config.MYSQL_PORT,
            "user": Config.MYSQL_USER,
            "password": Config.MYSQL_PASSWORD,
            "database": Config.MYSQL_DATABASE
        }

    # Konfigurasi keamanan session
    SESSION_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"  # Bisa "Strict" jika HTTPS
    SESSION_COOKIE_SECURE = False    # Ubah ke True jika sudah pakai HTTPS
