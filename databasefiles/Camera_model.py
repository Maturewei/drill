import sqlite3
class CameraTable:
    def __init__(self, ip, HTTP_PORT, RTSP_PORT, USERNAME, PASSWORD):
        self.Ip = ip
        self.HTTP_PORT = HTTP_PORT
        self.RTSP_PORT = RTSP_PORT
        self.USERNAME = USERNAME
        self.PASSWORD = PASSWORD

    def __repr__(self):
        return (f"CameraData(ip={self.Ip}, HTTP_PORT={self.HTTP_PORT}, "
                f"RTSP_PORT={self.RTSP_PORT}, USERNAME={self.USERNAME}, "
                f"PASSWORD={self.PASSWORD})")

class CameraManager:
    def __init__(self, db_name='databasefiles/tuizuan.db'):
        self.db_name = db_name
        self.create_table()

    def create_table(self):
        """创建摄像机表（如果不存在）。"""
        create_table_sql = '''
            CREATE TABLE IF NOT EXISTS camera (
                                IP TEXT PRIMARY KEY,
                                HTTP_PORT INT NOT NULL,
                                RTSP_PORT INT NOT NULL,
                                USERNAME TEXT NOT NULL,
                                PASSWORD TEXT NOT NULL
                            )
        '''
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(create_table_sql)
            conn.commit()

    def insert_camera(self, camera: CameraTable):
        """插入新摄像机记录。如果主键已存在则抛出异常。"""
        insert_sql = '''
            INSERT INTO camera (IP, HTTP_PORT, RTSP_PORT, USERNAME, PASSWORD)
            VALUES (?, ?, ?, ?, ?)
        '''
        # insert_sql = '''
        #               INSERT OR REPLACE INTO camera (IP, HTTP_PORT, RTSP_PORT, USERNAME, PASSWORD)
        #               VALUES (?, ?, ?, ?, ?)
        #           '''
        try:
            with sqlite3.connect(self.db_name) as conn:
                cursor = conn.cursor()
                cursor.execute(insert_sql, (
                    camera.Ip,
                    camera.HTTP_PORT,
                    camera.RTSP_PORT,
                    camera.USERNAME,
                    camera.PASSWORD,
                ))
                conn.commit()
        except sqlite3.IntegrityError as e:
            # 当主键冲突时抛出自定义异常
            if "UNIQUE constraint failed" in str(e):
                raise ValueError(f"{camera.Ip} already exists and insert Failed")


    def update_camera(self, ip, **kwargs):
        """更新指定 IP 的摄像机记录。"""
        update_sql = 'UPDATE camera SET '
        update_fields = []
        values = []

        for key, value in kwargs.items():
            update_fields.append(f"{key} = ?")
            values.append(value)

        update_sql += ', '.join(update_fields) + ' WHERE IP = ?'
        values.append(ip)

        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(update_sql, values)
            conn.commit()

    def delete_camera(self, ip):
        """删除指定 IP 的摄像机记录。"""
        delete_sql = 'DELETE FROM camera WHERE IP = ?'
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(delete_sql, (ip,))
            conn.commit()

        if cursor.rowcount == 0:
            raise ValueError(f"{ip} does not exist and deleted failed")

    def query_cameras(self):
        """查询所有摄像机记录。"""
        query_sql = 'SELECT * FROM camera'
        cameras = []
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(query_sql)
            results = cursor.fetchall()
            for row in results:
                cameras.append(CameraTable(*row))  # 将行解包为 CameraTable 实例
        return cameras

    def query_camera_by_ip(self, ip):
        """根据 IP 查询摄像机记录。"""
        query_sql = 'SELECT * FROM camera WHERE IP = ?'
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(query_sql, (ip,))
            result = cursor.fetchone()  # 获取查询结果

            if result:
                return CameraTable(*result)  # 如果存在，返回 CameraTable 实例
            else:
                return None