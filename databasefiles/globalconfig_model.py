import sqlite3

class GlobalConfigTable:
    def __init__(self, id,speed_frame, video_real_format, video_back_format, video_back_filepath, frame_loss_timeout):
        self.id = id
        self.speed_frame = speed_frame
        self.video_real_format = video_real_format
        self.video_back_format = video_back_format
        self.video_back_filepath = video_back_filepath
        self.frame_loss_timeout = frame_loss_timeout

    def __repr__(self):
        return (f"VideoSettings(speed_frame={self.speed_frame}, video_real_format={self.video_real_format}, "
                f"video_back_format={self.video_back_format}, video_back_filepath={self.video_back_filepath}, "
                f"frame_loss_timeout={self.frame_loss_timeout})")


class GlobalConfigTableManager:
    def __init__(self, db_name='databasefiles/tuizuan.db'):
        self.db_name = db_name
        self.create_table()

    def create_table(self):
        create_table_sql = '''
        CREATE TABLE IF NOT EXISTS GlobalConfig (
            ID INTEGER PRIMARY KEY, 
            SPEEDFRAME INTEGER,
            VIDEOREALFORMAT TEXT,
            VIDEOBACKFORMAT TEXT,
            VIDEOBACKFILEPATH TEXT,
            FRAMELOSSTIMEOUT INTEGER
        )
        '''
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(create_table_sql)

    def upsert_data(self, video_settings):
        # 检查是否已经存在数据
        existing_data = self.query_data()

        # 如果有数据的话，就更新
        if len(existing_data)>0:
            # 如果存在则更新
            self.update_data(video_settings)
        else:
            # 如果不存在则插入
            self.insert_data(video_settings)

    def insert_data(self, video_settings):
        insert_sql = '''
        INSERT INTO GlobalConfig (ID,SPEEDFRAME, VIDEOREALFORMAT, VIDEOBACKFORMAT, VIDEOBACKFILEPATH, FRAMELOSSTIMEOUT)
        VALUES (?,?, ?, ?, ?, ?)
        '''
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(insert_sql, (
                video_settings.id,
                video_settings.speed_frame,
                video_settings.video_real_format,
                video_settings.video_back_format,
                video_settings.video_back_filepath,
                video_settings.frame_loss_timeout
            ))
            conn.commit()

    def query_data(self):
        fetch_sql = 'SELECT * FROM GlobalConfig'
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(fetch_sql)
            results = cursor.fetchall()

            # 将每条记录转换为 VideoSettings 对象
            return [GlobalConfigTable(
                id=row[0],
                speed_frame=row[1],
                video_real_format=row[2],
                video_back_format=row[3],
                video_back_filepath=row[4],
                frame_loss_timeout=row[5]
            ) for row in results]

    def update_data(self, video_settings):
        update_sql = '''
        UPDATE GlobalConfig
        SET VIDEOREALFORMAT = ?, VIDEOBACKFORMAT = ?, VIDEOBACKFILEPATH = ?, FRAMELOSSTIMEOUT = ?, SPEEDFRAME = ?
        WHERE ID = 1;
        '''
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(update_sql, (
                video_settings.video_real_format,
                video_settings.video_back_format,
                video_settings.video_back_filepath,
                video_settings.frame_loss_timeout,
                video_settings.speed_frame
            ))
            conn.commit()

    def delete_data(self):
        delete_sql = 'DELETE FROM GlobalConfig WHERE ID = 1'
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute(delete_sql)
            conn.commit()

        if cursor.rowcount == 0:
            raise ValueError("data does not exist and deleted failed")
