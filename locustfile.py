from locust import HttpUser, task, between
import random

class Student(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        # 已取消訪客模式：存成績前必須先確認身分
        self.client.post("/auth/login", json={
            "class_name": "9年99班", "seat_no": random.randint(1, 99), "name": f"測試{random.randint(1, 999)}",
        })

    @task(3)
    def get_all_questions(self):
        self.client.get("/get_all_questions")

    @task(2)
    def leaderboard_get(self):
        self.client.get(f"/leaderboard?qtype={random.choice(['zhuyin', 'typo', 'application', 'compose'])}")

    @task(1)
    def leaderboard_post(self):
        self.client.post("/leaderboard", json={
            "qtype": random.choice(["zhuyin", "typo", "application", "compose"]),
            "duration": random.randint(60, 300),
            "answers": [{"idiom": idiom, "result": random.choice(["correct", "wrong", "timeout"])}
                        for idiom in ["杞人憂天", "水落石出", "口若懸河", "別開生面", "不言而喻"]],
        })
