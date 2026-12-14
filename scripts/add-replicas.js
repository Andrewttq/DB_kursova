// Завдання 15': додати в кожен шард ще 2 вузли-копії (запускає сервіс mongo-replicas
// з docker-compose.replicas.yml). Повторний запуск безпечний.
//
// rs.add() додає вузол у replica set. Новий вузол спочатку копіює всі дані з primary
// (initial sync), потім постійно дописує зміни з журналу операцій (oplog).

function waitFor(host) {
    while (true) {
        try {
            if (new Mongo(host).getDB("admin").runCommand({ ping: 1 }).ok === 1) return;
        } catch (e) { /* ще не готовий */ }
        print("чекаю " + host + " ...");
        sleep(2000);
    }
}

for (const n of [1, 2, 3]) {
    const extra = ["mongo-shard" + n + "b:27017", "mongo-shard" + n + "c:27017"];
    extra.forEach(waitFor);
    // Підключаємось до replica set шарда: команди підуть на його поточний primary.
    const conn = new Mongo("mongodb://mongo-shard" + n + ":27017," + extra.join(",") +
        "/?replicaSet=shard" + n + "RS");
    const admin = conn.getDB("admin");
    // Додаємо по одному вузлу: MongoDB дозволяє за раз додати лише один голосуючий вузол.
    for (const host of extra) {
        let added = false;
        for (let attempt = 1; attempt <= 30 && !added; attempt++) {
            // mongosh кидає виняток на помилку команди (напр., попередній reconfig ще
            // не завершився) — ловимо і пробуємо знову через 2 с.
            try {
                const config = admin.runCommand({ replSetGetConfig: 1 }).config;
                if (config.members.some(m => m.host === host)) { added = true; break; } // вже є
                const maxId = Math.max(...config.members.map(m => m._id));
                config.members.push({ _id: maxId + 1, host: host });
                config.version += 1;
                admin.runCommand({ replSetReconfig: config });
                print("shard" + n + "RS: додано " + host);
                added = true;
            } catch (e) {
                print("shard" + n + "RS: чекаю (" + (e.codeName || e.message) + ")");
                sleep(2000);
            }
        }
        if (!added) { print("shard" + n + "RS: не вдалося додати " + host); quit(1); }
    }
}
print("Готово: у кожного шарда 3 вузли. Стан видно на сайті в блоці «Стан системи».");
