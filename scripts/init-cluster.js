// Одноразове налаштування кластера MongoDB (запускає сервіс mongo-init з docker-compose.yml).
// Безпечно запускати повторно: те, що вже налаштовано, просто пропускається.
//
// Кроки:
//   1. дочекатися, поки всі вузли відповідають;
//   2. оголосити config server і кожен шард як replica set (поки з одного вузла;
//      ще по 2 копії додає docker-compose.replicas.yml);
//   3. через mongos додати 3 шарди в кластер;
//   4. увімкнути шардування колекції recipes.recipes за хешем _id;
//   5. створити індекси.

function waitFor(host) {
    while (true) {
        try {
            if (new Mongo(host).getDB("admin").runCommand({ ping: 1 }).ok === 1) return;
        } catch (e) { /* ще не готовий */ }
        print("чекаю " + host + " ...");
        sleep(2000);
    }
}

function initReplicaSet(host, id, isConfig) {
    waitFor(host);
    const admin = new Mongo(host).getDB("admin");
    // mongosh кидає виняток, якщо команда повернула помилку, тому ловимо
    // «already initialized» (код 23) — це означає, що replica set уже є.
    try {
        admin.runCommand({
            replSetInitiate: { _id: id, configsvr: isConfig, members: [{ _id: 0, host: host }] },
        });
        print(id + ": створено");
    } catch (e) {
        if (e.code === 23 || /already initialized/.test(e.message)) print(id + ": вже існує");
        else throw e;
    }
}

// Команда, яка при повторному запуску може відповісти «вже зроблено» — це не помилка.
function runIdempotent(admin, cmd, label) {
    try { admin.runCommand(cmd); print(label + ": ok"); }
    catch (e) { print(label + ": вже налаштовано (" + e.message + ")"); }
}

initReplicaSet("mongo-cfg:27017", "cfgRS", true);
initReplicaSet("mongo-shard1:27017", "shard1RS", false);
initReplicaSet("mongo-shard2:27017", "shard2RS", false);
initReplicaSet("mongo-shard3:27017", "shard3RS", false);

waitFor("mongos:27017");
const admin = new Mongo("mongos:27017").getDB("admin");

// mongos готовий не одразу: поки config server обирає primary, команди можуть падати.
for (let attempt = 1; attempt <= 60; attempt++) {
    try {
        ["shard1RS/mongo-shard1:27017", "shard2RS/mongo-shard2:27017", "shard3RS/mongo-shard3:27017"]
            .forEach(s => admin.runCommand({ addShard: s }));
        if (admin.runCommand({ listShards: 1 }).shards.length === 3) break;
    } catch (e) { print("кластер ще не готовий: " + e.message); }
    sleep(2000);
}

runIdempotent(admin, { enableSharding: "recipes" }, "enableSharding");
// hashed _id: рецепти рівномірно розкладаються по 3 шардах,
// а картка рецепта за id шукається рівно на одному шарді.
runIdempotent(admin, { shardCollection: "recipes.recipes", key: { _id: "hashed" } }, "shardCollection");

const db = new Mongo("mongos:27017").getDB("recipes");
// Індекс для фільтрів списку рецептів (кухня, час, калорії).
db.recipes.createIndex({ cuisine: 1, cook_time_min: 1, calories: 1 });
// Індекс для «всіх рецептів шефа».
db.recipes.createIndex({ chef_id: 1 });
// Індекс для списку рецептів за абеткою (сторінка «Рецепти» без фільтра часу).
db.recipes.createIndex({ name: 1 });

const shards = admin.runCommand({ listShards: 1 }).shards.map(s => s._id);
print("Кластер готовий, шарди: " + JSON.stringify(shards));
if (shards.length !== 3) quit(1);
// Перевіряємо, що колекція справді зашардована (а не просто «команда не впала»).
const sharded = new Mongo("mongos:27017").getDB("config").collections.findOne({ _id: "recipes.recipes" });
if (!sharded) { print("колекція recipes.recipes не зашардована"); quit(1); }
print("recipes.recipes зашардована за ключем " + JSON.stringify(sharded.key));
