"""Changes after which older saved data is lost, next to harmless ones that look alike.

(what has to be found, or "look: rule" when it is only listed, or None; files before; files after). The settings name the types that are saved.
"""

CONFIG = """
[saved]
types = ["**/saved/**"]
frozen = ["schemas/**/*.json", "**/old-files/**"]
filled = ["**/saved/*Settings.swift"]
reflected = ["**/stored/**"]
"""
SAVED, RISK = "saved-data", "data-at-risk"
LOOK = "look: " + SAVED
KOTLIN, SWIFT, RUST = "app/src/main/java/shop/saved/Order.kt", "ios/saved/Order.swift", "crates/shop/src/saved/order.rs"
SETTINGS = "ios/saved/OrderSettings.swift"
GSON = "app/src/main/java/shop/stored/Order.kt"
API = "app/src/main/java/shop/api/Order.kt"
STORE, STORE_TEST = "app/src/main/java/shop/OrderStore.kt", "app/src/test/java/shop/OrderStoreTest.kt"


def kotlin(*fields, extra=""):
    return "package shop.saved\n\nimport kotlinx.serialization.Serializable\n\n@Serializable\ndata class Order(\n" + "".join(f"    {one},\n" for one in fields) + ")\n" + extra


def enum(*values):
    return "package shop.saved\n\n@Serializable\nenum class Kind { " + ", ".join(values) + " }\n"


def swift(*fields, extra=""):
    return "struct Order: Codable, Equatable {\n" + "".join(f"    {one}\n" for one in fields) + extra + "}\n"


def kind(*values):
    return "enum Kind: String, Codable {\n" + "".join(f"    {one}\n" for one in values) + "}\n"


def numbers(*values):
    return kind(*values).replace("String", "Int")


def keys(*values):
    return "    enum CodingKeys: String, CodingKey {\n" + "".join(f"        {one}\n" for one in values) + "    }\n"


def rust(*fields, derive="Serialize, Deserialize", attribute=""):
    return f"#[derive(Debug, {derive})]\n{attribute}pub struct Order {{\n" + "".join(f"    {one},\n" for one in fields) + "}\n"


def modules(*types):
    """Return a file in which each module has an Order of its own."""
    return "\n\n".join(f"mod {name} {{\n" + rust("pub name: String", *fields) + "}\n" for name, fields in zip(("first", "second"), types))


def store(body):
    return "package shop\n\nimport java.io.File\n\nclass OrderStore(private val file: File) {\n    fun save(text: String) {\n        " + body + "\n    }\n}\n"


def plain(*fields, extra=""):
    """Return a class that says nothing about how it is saved."""
    return "package shop.stored\n\nimport com.google.gson.annotations.SerializedName\n\ndata class Order(\n" + "".join(f"    {one},\n" for one in fields) + ")" + (extra or "\n")


def plain_enum(*values):
    return "package shop.stored\n\nenum class Kind { " + ", ".join(values) + " }\n"


def gson(rule, before, after):
    """Return a case whose class gets other fields."""
    return rule, {GSON: plain(*before)}, {GSON: plain(*after)}


def with_nulls(rule, before, after):
    """Return the case of a field in a project whose Gson writes null as well."""
    json = {"app/src/main/java/shop/Store.kt": "package shop\n\nval gson = GsonBuilder().serializeNulls().create()\n"}
    return rule, {GSON: plain(before), **json}, {GSON: plain(after), **json}


def one(rule, before, after, path=KOTLIN):
    return rule, {path: before}, {path: after}


def with_json(rule, settings):
    """Return the case that a field is no longer null, in a project with these settings of its serializer."""
    json = {"app/src/main/java/shop/Codec.kt": "package shop\n\nval json = Json {\n    " + settings + "\n}\n"}
    return rule, {KOTLIN: kotlin("val name: String? = null"), **json}, {KOTLIN: kotlin('val name: String = ""'), **json}


NAME, COUNT = "val name: String", "val count: Int = 0"
STORE_CASE = "package shop\n\nclass OrderStoreTest {\n    @Test\n    fun keepsTheOldFile() {\n        OrderStore(broken).save(\"a\")\n        assertEquals(\"old\", broken.readText())\n    }\n}\n"

# Git takes the same lines under another ending for a renamed file
JAVA = "package shop.saved;\n\nimport java.io.Serializable;\n\n" + "".join(f"// line {number} of what an order is\n" for number in range(30)) + "final class Order implements Serializable {}\n"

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
    "ask for a field that has a default": one(SAVED, kotlin(NAME, COUNT), kotlin(NAME, "@Required " + COUNT)),
    "no longer ask for a field": one(None, kotlin(NAME, "@Required " + COUNT), kotlin(NAME, COUNT)),
    "remove a value after one with a function": one(SAVED, *(enum('OPEN { override fun label(): String { return "a"; } }', *rest) for rest in (["SENT"], []))),
    "rename a value and read the old name as well": one(None, enum("OPEN", "SENT"), enum('@JsonNames("OPEN") STARTED', "SENT")),
    "take a default away after one that compares in brackets": one(SAVED, kotlin(NAME, "val large: Boolean = (LIMIT > 10)", COUNT), kotlin(NAME, "val large: Boolean = (LIMIT > 10)", "val count: Int")),
    "take a default away after one that compares without spaces": one(SAVED, kotlin(NAME, "val small: Boolean = (size<LIMIT)", COUNT), kotlin(NAME, "val small: Boolean = (size<LIMIT)", "val count: Int")),
    "take a default away after one that compares": one(SAVED, kotlin(NAME, "val small: Boolean = LIMIT < 10", COUNT), kotlin(NAME, "val small: Boolean = LIMIT < 10", "val count: Int")),
    "no longer read an empty value": one(SAVED, kotlin("val name: String?"), kotlin(NAME)),
    "no longer read an empty value and have a default": one(SAVED, kotlin('val name: String? = "a"'), kotlin('val name: String = "a"')),
    "no longer read an empty value that has to be there": one(SAVED, kotlin("@Required val name: String? = null"), kotlin('val name: String = ""')),
    "no longer read an empty value that is always written": one(SAVED, kotlin("@EncodeDefault(EncodeDefault.Mode.ALWAYS) val name: String? = null"), kotlin('val name: String = ""')),
    "no longer read an empty value that is never written": one(None, kotlin("@EncodeDefault(EncodeDefault.Mode.NEVER) val name: String? = null"), kotlin('val name: String = ""')),
    "no longer read an empty value that the serializer writes": with_json(SAVED, "encodeDefaults = true"),
    "read an empty value that the serializer writes as the default": with_json(None, "encodeDefaults = true; coerceInputValues = true"),
    "no longer read an empty value that the serializer leaves out": with_json(None, "encodeDefaults = false // encodeDefaults = true is not needed"),
    "no longer read an empty value that was left out": one(None, kotlin("val name: String? = null"), kotlin('val name: String = ""')),
    "say something about the last field": one(None, "@Serializable\ndata class Order(val name: String?)\n", "@Serializable\ndata class Order(\n    val name: String? // as the customer writes it\n)\n"),
    "rename a field, read the old name and lose the default": one(SAVED, kotlin('val name: String = ""', COUNT), kotlin('@JsonNames("name") val title: String', COUNT)),
    "rename a field, read the old name and another type": one(LOOK, kotlin(NAME, COUNT), kotlin('@JsonNames("name") val title: Int', COUNT)),
    "write a Java class in Kotlin": (None, {KOTLIN.replace(".kt", ".java"): JAVA, KOTLIN: None}, {KOTLIN.replace(".kt", ".java"): None, KOTLIN: JAVA.replace("final ", "")}),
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

NESTED = "    struct Meta: Codable {\n        var id: String\n        enum CodingKeys: String, CodingKey {\n            case id\n        }\n    }\n"
READS_ITSELF = "    struct Meta: Codable {\n        var id: String\n        init(from decoder: Decoder) throws {\n            id = try old(decoder)\n        }\n    }\n"

SWIFT_CASES = {
    "add a field in Swift": one(SAVED, swift("var name: String"), swift("var name: String", "var count: Int"), SWIFT),
    "add a field with a default in Swift": one(SAVED, swift("var name: String"), swift("var name: String", "var count: Int = 0"), SWIFT),
    "add a field that does not say its type in Swift": one(SAVED, swift("var name: String"), swift("var name: String", "var isOpen = false"), SWIFT),
    "add a field to settings that are filled up in Swift": one(None, swift("var name: String"), swift("var name: String", "var isOpen = false"), SETTINGS),
    "rename all fields of settings that are filled up in Swift": one(SAVED, swift("var first: String", "var last: String"), swift("var given: String", "var family: String"), SETTINGS),
    "take the value of a constant away in Swift": one(None, swift("let count: Int = 0"), swift("let count: Int"), SWIFT),
    "make a field a constant in Swift": one(LOOK, swift("let count: Int"), swift("let count: Int = 0"), SWIFT),
    "remove a constant in Swift": one(None, swift("var name: String", "let count = 0"), swift("var name: String"), SWIFT),
    "add a field beside a type with keys in Swift": one(SAVED, swift("var name: String", extra=NESTED), swift("var name: String", "var count: Int", extra=NESTED), SWIFT),
    "add a field beside a type that reads itself in Swift": one(SAVED, swift("var name: String", extra=READS_ITSELF), swift("var name: String", "var count: Int", extra=READS_ITSELF), SWIFT),
    "add a field and read it in an extension in Swift": one(None, swift("var name: String"), swift("var name: String", "var count: Int") + "\nextension Order {\n    init(from decoder: Decoder) throws {\n        count = 0\n    }\n}\n", SWIFT),
    "add a field that may be missing in Swift": one(None, swift("var name: String"), swift("var name: String", "var count: Int!", "var size: Optional<Int>"), SWIFT),
    "add a field that is watched in Swift": one(SAVED, swift("var name: String"), swift("var name: String", "var count: Int { didSet { print(count) } }"), SWIFT),
    "watch a field in Swift": one(None, swift("var count: Int"), swift("var count: Int {", "    willSet { print(count) }", "}"), SWIFT),
    "say the numbers that the values have in Swift": one(None, numbers("case pending", "case sent, lost"), numbers("case pending = 0", "case sent = 0x1", "case lost = 2"), SWIFT),
    "rename a value that is saved as a number in Swift": one(None, numbers("case pending", "case sent"), numbers("case open", "case sent"), SWIFT),
    "put a value before the others in Swift": one(SAVED, numbers("case pending", "case sent"), numbers("case lost", "case pending", "case sent"), SWIFT),
    "put a value with its own number before the others in Swift": one(None, numbers("case pending = 1", "case sent"), numbers("case lost = 0", "case pending, sent"), SWIFT),
    "remove a value that is saved as a number in Swift": one(SAVED, numbers("case pending", "case sent"), numbers("case pending"), SWIFT),
    "add a field to a type that is saved by an extension in Swift": one(SAVED, *("struct Order {\n" + fields + "}\n\nextension Order: Codable {}\n" for fields in ("    var name: String\n", "    var name: String\n    var count: Int\n")), SWIFT),
    "add a field without a key in an extension in Swift": one(None, *(swift(*fields) + "\nextension Order {\n" + keys("case name") + "}\n" for fields in (["var name: String"], ["var name: String", "var count: Int = 0"])), SWIFT),
    "begin with a text instead of a number in Swift": one(LOOK, swift("var count = 0"), swift('var count = "0"'), SWIFT),
    "say the type that a first value has in Swift": one(None, swift("var count = 0", "var open = true"), swift("var count: Int = 0", "var open: Bool = true"), SWIFT),
    "make a record of an enum in Swift": one(SAVED, kind("case pending").replace("Kind", "Order"), swift("var name: String"), SWIFT),
    "make a record of an enum and read both in Swift": one("look: " + SAVED, kind("case pending").replace("Kind", "Order"), swift("var name: String", "init(from decoder: Decoder) throws { name = try read(decoder) }"), SWIFT),
    "add a field beside a type with the same name that reads itself in Swift": one(SAVED, *("struct A {\n" + swift(*fields) + "}\n\nstruct B {\n" + swift("var name: String") + "}\n\nextension B.Order {\n    init(from decoder: Decoder) throws { name = try read(decoder) }\n}\n" for fields in (["var name: String"], ["var name: String", "var count: Int"])), SWIFT),
    "add a field to an inner type that reads itself in Swift": one(None, *("struct A {\n" + swift(*fields) + "}\n\nextension A.Order {\n    init(from decoder: Decoder) throws { name = try read(decoder) }\n}\n" for fields in (["var name: String"], ["var name: String", "var count: Int"])), SWIFT),
    "say the type of a field in Swift": one(None, swift("var isOpen = false"), swift("var isOpen: Bool = false"), SWIFT),
    "add a constant in Swift": one(None, swift("var name: String"), swift("var name: String", "let limit = 3", "static var all = 3"), SWIFT),
    "add an optional field in Swift": one(None, swift("var name: String"), swift("var name: String", "var count: Int?"), SWIFT),
    "add a field that is computed in Swift": one(None, swift("var name: String"), swift("var name: String", "var count: Int { name.count }"), SWIFT),
    "add a field and read it in Swift": one(None, swift("var name: String"), swift("var name: String", "var count: Int", extra="    init(from decoder: Decoder) throws {\n        count = 0\n    }\n"), SWIFT),
    "rename all fields and read the old names in Swift": one(LOOK, swift("var first: String", "var last: String"), swift("var given: String", "var family: String", extra='    init(from decoder: Decoder) throws {\n        given = try old(decoder, "first")\n        family = try old(decoder, "last")\n    }\n'), SWIFT),
    "rename all fields in Swift": one(SAVED, swift("var first: String", "var last: String"), swift("var given: String", "var family: String"), SWIFT),
    "say something about a value in Swift": one(None, kind('case pending = "pending"', "case sent, lost(Int, String)"), kind('case pending = "pending" // waiting', "case sent, lost(Int, String) /* gone, maybe */"), SWIFT),
    "save a value under another name in Swift": one(SAVED, kind('case pending = "pending"', "case sent"), kind('case pending = "waiting"', "case sent"), SWIFT),
    "say something about a key in Swift": one(None, swift("var name: String", "var count: Int = 0", extra=keys('case name = "n"')), swift("var name: String", "var count: Int = 0", extra=keys('case name = "n" // without the count')), SWIFT),
    "add a field without a key in Swift": one(None, swift("var name: String", extra="    enum CodingKeys: String, CodingKey {\n        case name\n    }\n"),
                                              swift("var name: String", "var count: Int = 0", extra="    enum CodingKeys: String, CodingKey {\n        case name\n    }\n"), SWIFT),
}

RUST_CASES = {
    "add a field in Rust": one(SAVED, rust("pub name: String"), rust("pub name: String", "pub count: u32"), RUST),
    "add a field with a default in Rust": one(None, rust("pub name: String"), rust("pub name: String", "#[serde(default)]\n    pub count: u32"), RUST),
    "add an optional field in Rust": one(None, rust("pub name: String"), rust("pub name: String", "pub count: Option<u32>"), RUST),
    "write an optional field with a space in Rust": one(None, rust("pub count: Option<u32>"), rust("pub count: Option <u32>"), RUST),
    "add an optional field with its module in Rust": one(None, rust("pub name: String"), rust("pub name: String", "pub count: std::option::Option<u32>"), RUST),
    "no longer write a type and ask for more in Rust": one(SAVED, rust("pub name: String"), rust("pub name: String", "pub count: u32", derive="Deserialize"), RUST),
    "read a field that was only written in Rust": one(None, rust("pub name: String", "#[serde(skip_deserializing)]\n    pub count: u32"), rust("pub name: String", "pub count: u32"), RUST),
    "ask for a field that was never written in Rust": one(SAVED, rust("pub name: String", "#[serde(default, skip_serializing)]\n    pub count: u32"), rust("pub name: String", "pub count: u32"), RUST),
    "remove a field that was never written in Rust": one(None, rust("pub name: String", "#[serde(default, skip_serializing)]\n    pub count: u32"), rust("pub name: String"), RUST),
    "write a map with a space in Rust": one(None, rust("pub count: HashMap<String, u32>"), rust("pub count: HashMap <String, u32>"), RUST),
    "remove a field of a type that refuses what it does not know in Rust": one(SAVED, *(rust(*fields, attribute="#[serde(deny_unknown_fields)]\n") for fields in (["pub name: String", "pub count: u32"], ["pub name: String"])), RUST),
    "take the default away in Rust": one(SAVED, rust("pub name: String", "#[serde(default)]\n    pub count: u32"), rust("pub name: String", "pub count: u32"), RUST),
    "write about a setting in Rust": one(None, rust("pub name: String"), rust("pub name: String", attribute="// deny_unknown_fields would refuse old files\n"), RUST),
    "write about a setting of a field in Rust": one(SAVED, rust("pub name: String"), rust("pub name: String", "#[serde(\n        // no default: 0 is a real count\n        rename = \"n\")]\n    pub count: u32"), RUST),
    "add a field that is called default in Rust": one(SAVED, rust("pub name: String"), rust("pub name: String", '#[serde(rename = "default")]\n    pub count: u32'), RUST),
    "add a field to the second of two types with one name in Rust": one(SAVED, modules([], []), modules([], ["pub count: u32"]), RUST),
    "add a type with a name that there is already in Rust": one(None, modules([]), modules(["pub count: u32"], []).replace("first", "other"), RUST),
    "change the order of two types with one name in Rust": one(None, modules([], ["pub count: u32"]), "".join(reversed(modules([], ["pub count: u32"]).split("\n\n"))), RUST),
    "no longer read an empty value of a field with the name of a setting in Rust": one(SAVED, rust('#[serde(rename = "skip_serializing_if")]\n    pub count: Option<i64>'), rust('#[serde(default, rename = "skip_serializing_if")]\n    pub count: i64'), RUST),
    "add a field to a type with defaults in Rust": one(None, rust("pub name: String", attribute="#[serde(default)]\n"), rust("pub name: String", "pub count: u32", attribute="#[serde(default)]\n"), RUST),
    "no longer read an empty value in Rust": one(SAVED, rust("pub count: Option<i64>"), rust("#[serde(default)]\n    pub count: i64"), RUST),
    "no longer read an empty value that was never written in Rust": one(None, rust('#[serde(skip_serializing_if = "Option::is_none")]\n    pub count: Option<i64>'), rust("#[serde(default)]\n    pub count: i64"), RUST),
    "rename a field and keep an alias in Rust": one(None, rust("pub name: String"), rust('#[serde(alias = "name")]\n    pub title: String'), RUST),
    "change the style of all names in Rust": one(SAVED, rust("pub first_name: String", "pub last_name: String"), rust("pub first_name: String", "pub last_name: String", attribute='#[serde(rename_all = "camelCase")]\n'), RUST),
    "say the style that the names have in Rust": one(None, rust("pub first_name: String", "pub last_name: String"), rust("pub first_name: String", "pub last_name: String", attribute='#[serde(rename_all = "snake_case")]\n'), RUST),
    "write the style as single names in Rust": one(None, rust("pub first_name: String", "pub last_name: String", attribute='#[serde(rename_all = "camelCase")]\n'),
                                                   rust('#[serde(rename = "firstName")]\n    pub first_name: String', '#[serde(rename = "lastName")]\n    pub last_name: String'), RUST),
    "change the style of the values in Rust": one(SAVED, *(f'#[derive(Serialize, Deserialize)]\n#[serde(rename_all = "{style}")]\nenum Kind {{ OnSale, SoldOut }}\n' for style in ("snake_case", "kebab-case")), RUST),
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
    "write about a deletion in Python": one(None, "def clean(path):\n    print(path)\n", "def clean(path):\n    # os.remove(path)\n    print(path)  # path.unlink() comes later\n", "shop/store.py"),
    "delete a file in Python": one("look: " + RISK, "def clean(path):\n    print(path)\n", "def clean(path):\n    path.unlink()  # not needed any more\n", "shop/store.py"),
    "delete a file that is asked for on the spot": one("look: " + RISK, store("file.readText()"), store("File(folder, name(text)).delete()"), STORE),
    "delete a file if there is one": one("look: " + RISK, store("file.readText()"), store("find(text)?.takeIf(File::exists)\n        last?.delete()"), STORE),
    "delete rows in small letters": one("look: " + RISK, store("println(text)"), store('db.execSQL("delete from orders")'), STORE),
    "say what could not be deleted": one(None, store("println(text)"), store('println("could not delete from the list")\n        show("Delete from playlist")'), STORE),
    "ask a service to delete": one(None, store("file.readText()"), store("Request.Builder().url(text).delete().build()"), STORE),
    "write about a deletion": one(None, store("println(text)"), store('// file.delete() would lose the order\n        println("file.delete()")'), STORE),
    "write over the old file and say so in Swift": one("look: " + RISK, "func save() {}\n", "func save() {\n    try text.write(toFile: path, atomically: false, encoding: .utf8)\n}\n", SWIFT),
    "write the old file in one step by its older name in Swift": one(None, "func save() {}\n", "func save() {\n    try text.write(toFile: path, atomically: true, encoding: .utf8)\n}\n", SWIFT),
    "write the old file in one step in Swift": one(None, "func save() {}\n", "func save() {\n    try data.write(to: url, options: .atomic)\n}\n", SWIFT),
}

# What Gson 2.15 does with each of these was tried out. ID has no default value, so nothing else in its class gets one either
# The line with the closing bracket of the class comes first
SECOND = " : Row {\n    constructor() : this(0L)\n}\n"
NEXT = " : Row\n\nclass Line(val id: Long) {\n    constructor() : this(0L)\n}\n"
ID, TAGS, COUNT = "val id: Long", "val tags: List<String> = emptyList()", "val count: Int = 5"
REFLECTED_CASES = {
    "add a list with a default that Gson does not use": gson(SAVED, [ID], [ID, TAGS]),
    "add a text without a default for Gson": gson(SAVED, [ID], [ID, "val name: String"]),
    "add a field that may be empty for Gson": gson(None, [ID], [ID, "val tags: List<String>? = emptyList()", "val name: String?"]),
    "add a list to a class in which every field has a default": gson(None, ["val id: Long = 1"], ["val id: Long = 1", TAGS]),
    "add a number that starts at zero for Gson": gson(None, [ID], [ID, "val at: Long = 0L", "val rate: Float = 0f", "val open: Boolean = false"]),
    "add a number that does not start at zero for Gson": gson(LOOK, [ID], [ID, COUNT]),
    "add a switch that is on for Gson": gson(LOOK, [ID], [ID, "val open: Boolean = true"]),
    "add a number without a default for Gson": gson(LOOK, [ID], [ID, "val count: Int"]),
    "add the first field without a default for Gson": gson(SAVED, [TAGS], [TAGS, "val at: Long"]),
    "add the first number without a default to numbers for Gson": gson(LOOK, [COUNT], [COUNT, "val at: Long"]),
    "give a field its first default for Gson": gson(None, [ID, "val name: String"], [ID, 'val name: String = ""']),
    "no longer allow null for Gson": gson(SAVED, [ID, "val name: String? = null"], [ID, 'val name: String = ""']),
    "allow null for Gson": gson(None, [ID, "val name: String"], [ID, "val name: String? = null"]),
    "rename a field for Gson": gson(LOOK, [ID, "val name: String"], [ID, "val title: String?"]),
    "rename a field for Gson and read the old name": gson(None, [ID, "val name: String"], [ID, '@SerializedName(value = "title", alternate = ["name"]) val title: String']),
    "rename a field for Gson and keep its name in the file": gson(None, [ID, "val name: String"], [ID, '@field:SerializedName("name") val title: String']),
    "rename all fields for Gson": gson(SAVED, [ID, "val name: String"], ["val key: Long?", "val title: String?"]),
    "remove a field that Gson read": gson(LOOK, [ID, TAGS], [ID]),
    "add a field that Gson leaves out": gson(None, [ID], [ID, "@Transient val cache: Map<String, String> = emptyMap()"]),
    "turn a number into a text for Gson": gson(None, [ID], ["val id: String"]),
    "turn a text into a number for Gson": gson(LOOK, ["val id: String"], [ID]),
    "make a number larger for Gson": gson(None, ["val id: Int"], [ID]),
    "remove an enum value that Gson read": one(SAVED, plain_enum("New", "Sent"), plain_enum("New"), GSON),
    "rename an enum value for Gson": one(SAVED, plain_enum("New", "Sent"), plain_enum("New", "Shipped"), GSON),
    "rename an enum value for Gson and read the old one": one(None, plain_enum("New", "Sent"), plain_enum("New", '@SerializedName("Sent") Shipped'), GSON),
    "add an enum value for Gson": one(None, plain_enum("New"), plain_enum("New", "Sent"), GSON),
    "remove the only enum value for Gson": one(SAVED, plain_enum("New"), "package shop.stored\n\nenum class Kind {}\n", GSON),
    "rename a field for Gson with the older name first": gson(SAVED, [ID, '@SerializedName(alternate = ["old"], value = "name") val name: String'], [ID, '@SerializedName(alternate = ["old"], value = "title") val name: String']),
    "no longer allow null in a class with defaults for Gson": gson(None, ["val name: String? = null"], ['val name: String = ""']),
    "no longer allow null when Gson writes it": with_nulls(SAVED, "val name: String? = null", 'val name: String = ""'),
    "no longer allow null for a number when Gson writes it": with_nulls(None, "val at: Long? = null", "val at: Long = 0L"),
    "add a list to a class with a second constructor for Gson": one(None, plain(ID, extra=SECOND), plain(ID, TAGS, extra=SECOND), GSON),
    "add a list next to a class with a second constructor for Gson": one(SAVED, plain(ID, extra=NEXT), plain(ID, TAGS, extra=NEXT), GSON),
    "add a class that Gson reads": one(None, plain(ID), plain(ID, extra="\n\ndata class Line(val name: String)\n"), GSON),
    "add a function to a class that Gson reads": one(None, plain(ID), plain(ID).replace(")\n", ") {\n    fun name(text: String = \"\") = text + id\n}\n"), GSON),
    "move a class that Gson reads and add a list": (SAVED, {GSON: plain(ID)}, {GSON: None, GSON.replace("Order.kt", "Orders.kt"): plain(ID, TAGS)}),
    "move a class that Gson reads out of the named files and add a list": (SAVED, {GSON: plain(ID)}, {GSON: None, API: plain(ID, TAGS)}),
    "add a list to a class that no setting names": one(None, plain(ID), plain(ID, TAGS), API),
}

CASES = {**REFLECTED_CASES, **KOTLIN_CASES, **SWIFT_CASES, **RUST_CASES, **FILE_CASES, **RISK_CASES}
