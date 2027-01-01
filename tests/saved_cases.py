"""Changes after which older saved data is lost, next to harmless ones that look alike.

(what has to be found, or "look: rule" when it is only listed, or None; files before; files after). The settings name the types that are saved.
"""

CONFIG = """
[saved]
types = ["**/saved/**"]
frozen = ["schemas/**/*.json", "**/old-files/**"]
"""
SAVED, RISK = "saved-data", "data-at-risk"
LOOK = "look: " + SAVED
KOTLIN, SWIFT, RUST = "app/src/main/java/shop/saved/Order.kt", "ios/saved/Order.swift", "crates/shop/src/saved/order.rs"
API = "app/src/main/java/shop/api/Order.kt"
STORE, STORE_TEST = "app/src/main/java/shop/OrderStore.kt", "app/src/test/java/shop/OrderStoreTest.kt"


def kotlin(*fields, extra=""):
    return "package shop.saved\n\nimport kotlinx.serialization.Serializable\n\n@Serializable\ndata class Order(\n" + "".join(f"    {one},\n" for one in fields) + ")\n" + extra


def enum(*values):
    return "package shop.saved\n\n@Serializable\nenum class Kind { " + ", ".join(values) + " }\n"


def swift(*fields, extra=""):
    return "struct Order: Codable, Equatable {\n" + "".join(f"    {one}\n" for one in fields) + extra + "}\n"


def rust(*fields, derive="Serialize, Deserialize", attribute=""):
    return f"#[derive(Debug, {derive})]\n{attribute}pub struct Order {{\n" + "".join(f"    {one},\n" for one in fields) + "}\n"


def store(body):
    return "package shop\n\nimport java.io.File\n\nclass OrderStore(private val file: File) {\n    fun save(text: String) {\n        " + body + "\n    }\n}\n"


def one(rule, before, after, path=KOTLIN):
    return rule, {path: before}, {path: after}


NAME, COUNT = "val name: String", "val count: Int = 0"
STORE_CASE = "package shop\n\nclass OrderStoreTest {\n    @Test\n    fun keepsTheOldFile() {\n        OrderStore(broken).save(\"a\")\n        assertEquals(\"old\", broken.readText())\n    }\n}\n"

KOTLIN_CASES = {
    "add a field that has to be there": one(SAVED, kotlin(NAME), kotlin(NAME, "val count: Int")),
    "add a field that may be null but has to be there": one(SAVED, kotlin(NAME), kotlin(NAME, "val count: Int?")),
    "add a field with a default": one(None, kotlin(NAME), kotlin(NAME, COUNT)),
    "add a field with a default that looks like more": one(None, kotlin(NAME), kotlin(NAME, 'val note: Map<String, List<Int>> = mapOf("a" to listOf(1))')),
    "add a field that is not saved": one(None, kotlin(NAME), kotlin(NAME, "@Transient val count: Int = 0")),
    "take the default away": one(SAVED, kotlin(NAME, COUNT), kotlin(NAME, "val count: Int")),
    "rename a field": one(SAVED, kotlin(NAME, COUNT), kotlin("val title: String", COUNT)),
    "rename a field and keep the saved name": one(None, kotlin(NAME, COUNT), kotlin('@SerialName("name") val title: String', COUNT)),
    "rename a field and read the old name as well": one(None, kotlin(NAME, COUNT), kotlin('@JsonNames("name") val title: String', COUNT)),
    "rename a field with a default": one(LOOK, kotlin(NAME, COUNT), kotlin(NAME, "val number: Int = 0")),
    "remove a field": one(LOOK, kotlin(NAME, COUNT), kotlin(NAME)),
    "make a number wider": one(None, kotlin(NAME, COUNT), kotlin(NAME, "val count: Long = 0")),
    "make a number narrower": one(LOOK, kotlin(NAME, "val count: Long = 0"), kotlin(NAME, COUNT)),
    "make a field optional": one(None, kotlin(NAME), kotlin("val name: String? = null")),
    "write the type with its package": one(None, kotlin("val at: Instant"), kotlin("val at: java.time.Instant")),
    "move the fields around": one(None, kotlin(NAME, COUNT), kotlin(COUNT, NAME)),
    "add a function below": one(None, kotlin(NAME), kotlin(NAME, extra="\nfun Order.label(count: Int) = name + count\n")),
    "move the type to another file": (None, {KOTLIN: kotlin(NAME)}, {KOTLIN: None, KOTLIN.replace("Order.kt", "Orders.kt"): kotlin(NAME)}),
    "move the type to another file and lose a field": (LOOK, {KOTLIN: kotlin(NAME, COUNT)}, {KOTLIN: None, KOTLIN.replace("Order.kt", "Orders.kt"): kotlin(NAME)}),
    "remove a value of an enum": one(SAVED, enum("New", "Paid", "Sent"), enum("New", "Sent")),
    "add a value to an enum": one(None, enum("New", "Paid"), enum("New", "Sent", "Paid")),
    "rename a value of an enum and keep the saved name": one(None, enum("New", "Paid"), enum("New", '@SerialName("Paid") Done')),
    "give a protobuf number to another field": one(LOOK, kotlin("@ProtoNumber(1) val name: String = \"\""), kotlin("@ProtoNumber(1) val title: String = \"\"")),
    "rename a protobuf field": one(LOOK, kotlin("@ProtoNumber(2) val name: String = \"\""), kotlin("@ProtoNumber(2) val label: String = \"\"")),
    "change the answer of a service": one(None, kotlin(NAME), kotlin(NAME, "val count: Int"), path=API),
}

SWIFT_CASES = {
    "add a field in Swift": one(SAVED, swift("var name: String"), swift("var name: String", "var count: Int"), SWIFT),
    "add a field with a default in Swift": one(SAVED, swift("var name: String"), swift("var name: String", "var count: Int = 0"), SWIFT),
    "add an optional field in Swift": one(None, swift("var name: String"), swift("var name: String", "var count: Int?"), SWIFT),
    "add a field that is computed in Swift": one(None, swift("var name: String"), swift("var name: String", "var count: Int { name.count }"), SWIFT),
    "add a field and read it in Swift": one(None, swift("var name: String"), swift("var name: String", "var count: Int", extra="    init(from decoder: Decoder) throws {\n        count = 0\n    }\n"), SWIFT),
    "add a field without a key in Swift": one(None, swift("var name: String", extra="    enum CodingKeys: String, CodingKey {\n        case name\n    }\n"),
                                              swift("var name: String", "var count: Int = 0", extra="    enum CodingKeys: String, CodingKey {\n        case name\n    }\n"), SWIFT),
}

RUST_CASES = {
    "add a field in Rust": one(SAVED, rust("pub name: String"), rust("pub name: String", "pub count: u32"), RUST),
    "add a field with a default in Rust": one(None, rust("pub name: String"), rust("pub name: String", "#[serde(default)]\n    pub count: u32"), RUST),
    "add an optional field in Rust": one(None, rust("pub name: String"), rust("pub name: String", "pub count: Option<u32>"), RUST),
    "add a field to a type with defaults in Rust": one(None, rust("pub name: String", attribute="#[serde(default)]\n"), rust("pub name: String", "pub count: u32", attribute="#[serde(default)]\n"), RUST),
    "no longer read an empty value in Rust": one(SAVED, rust("pub count: Option<i64>"), rust("#[serde(default)]\n    pub count: i64"), RUST),
    "no longer read an empty value that was never written in Rust": one(None, rust('#[serde(skip_serializing_if = "Option::is_none")]\n    pub count: Option<i64>'), rust("#[serde(default)]\n    pub count: i64"), RUST),
    "rename a field and keep an alias in Rust": one(None, rust("pub name: String"), rust('#[serde(alias = "name")]\n    pub title: String'), RUST),
    "change the style of all names in Rust": one(SAVED, rust("pub first_name: String", "pub last_name: String"), rust("pub first_name: String", "pub last_name: String", attribute='#[serde(rename_all = "camelCase")]\n'), RUST),
    "refuse what is not known in Rust": one(SAVED, rust("pub name: String"), rust("pub name: String", attribute="#[serde(deny_unknown_fields)]\n"), RUST),
    "write the type with its module in Rust": one(None, rust("pub kind: Kind"), rust("pub kind: crate::saved::Kind"), RUST),
    "change what is only read in Rust": one(None, rust("pub name: String", derive="Deserialize"), rust("pub name: String", "pub count: u32", derive="Deserialize"), RUST),
}

SCHEMA = "schemas/shop/7.json"
FILE_CASES = {
    "edit the schema of a version that is out": one(SAVED, '{"version": 7}\n', '{"version": 7, "tables": []}\n', SCHEMA),
    "delete a file that an old version wrote": (SAVED, {"app/src/test/old-files/v1.txt": "a\n"}, {"app/src/test/old-files/v1.txt": None}),
    "add the schema of a new version": (None, {SCHEMA: '{"version": 7}\n'}, {SCHEMA: '{"version": 7}\n', "schemas/shop/8.json": '{"version": 8}\n'}),
    "ask for a setting under another name": one(LOOK, 'package shop\n\nval DARK = booleanPreferencesKey("dark")\n', 'package shop\n\nval DARK = booleanPreferencesKey("dark_mode")\n', STORE),
    "move a setting to another file": (None, {STORE: 'package shop\n\nval DARK = booleanPreferencesKey("dark")\n'},
                                       {STORE: "package shop\n", "app/src/main/java/shop/Look.kt": 'package shop\n\nval DARK = booleanPreferencesKey("dark")\n'}),
}

RISK_CASES = {
    "write over the old file": one("look: " + RISK, store("println(text)"), store("file.writeText(text)"), STORE),
    "delete the old file": one("look: " + RISK, store("println(text)"), store("file.delete()"), STORE),
    "delete a folder in Rust": one("look: " + RISK, "pub fn clean() {}\n", 'pub fn clean() {\n    let _ = std::fs::remove_dir_all("a");\n}\n', RUST),
    "delete rows": one("look: " + RISK, store("println(text)"), store('db.execute("DELETE FROM orders WHERE name = ?", text)'), STORE),
    "delete a file with a test": (None, {STORE: store("println(text)")}, {STORE: store("file.delete()"), STORE_TEST: STORE_CASE}),
    "delete a file in Rust with a test beside it": one(None, "pub fn clean() {}\n", 'pub fn clean() {\n    let _ = std::fs::remove_file("a");\n}\n\n#[cfg(test)]\nmod tests {\n    #[test]\n    fn keeps_the_rest() {\n        super::clean();\n        assert!(std::path::Path::new("b").exists());\n    }\n}\n', RUST),
    "move a deletion to another file": (None, {STORE: store("file.delete()")}, {STORE: store("println(text)"), STORE.replace("OrderStore", "Files"): "package shop\n\nfun clean(file: File) {\n        file.delete()\n}\n"}),
    "write about a deletion": one(None, store("println(text)"), store('// file.delete() would lose the order\n        println("file.delete()")'), STORE),
    "write the old file in one step in Swift": one(None, "func save() {}\n", "func save() {\n    try data.write(to: url, options: .atomic)\n}\n", SWIFT),
}

CASES = {**KOTLIN_CASES, **SWIFT_CASES, **RUST_CASES, **FILE_CASES, **RISK_CASES}
