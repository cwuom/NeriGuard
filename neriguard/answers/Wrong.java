package neriguard.answers;

import java.io.FileOutputStream;
import java.io.OutputStream;
import java.lang.reflect.Array;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.lang.reflect.ParameterizedType;
import java.lang.reflect.Proxy;
import java.lang.reflect.Type;
import java.lang.reflect.WildcardType;
import java.math.BigDecimal;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.HashMap;
import java.util.HashSet;
import java.util.IdentityHashMap;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.function.Function;
import java.util.function.Supplier;
import java.util.stream.Stream;

/**
 * NeriGuard puts this file here while it asks whether the new tests notice wrong answers of the code, and takes it away afterwards.
 *
 * A function that a test calls gives another result, or does nothing. Calls from the shipped code itself get the right answer:
 * two mistakes that undo each other would look like a test that notices nothing.
 */
public final class Wrong {
    private static final String FOLDER = ".";
    /** 1: the functions run and their results are changed; one without a result does nothing. 2: none of them runs, where something can stand in for the result. */
    private static final int ROUND = 1;
    /** So many values are looked at to tell two questions apart. */
    private static final int MARKED = 2000;
    private static final Object NONE = new Object();
    private static final Set<String> TESTS = lines("tests"), SHIPPED = lines("shipped"), NAMES = lines("names"), SAID = new HashSet<>();
    private static final Map<Object, Integer> SEEN = new IdentityHashMap<>();
    private static final Map<String, Map<String, Integer>> ASKED = new HashMap<>();
    private static final Map<String, String> LAST = new HashMap<>();
    private static final Map<String, Object> FIRST = new HashMap<>();
    private static final Map<Integer, Throwable> FAILURES = new HashMap<>();
    private static final Object WALKER;
    private static final Method WALK, CLASS, METHOD, FILE;

    static {
        Object walker = null;
        Method walk = null, declaring = null, method = null, file = null;
        try {
            // Not every compiler here knows this class, but every Java since 9 has it
            Class<?> type = Class.forName("java.lang.StackWalker"), option = Class.forName("java.lang.StackWalker$Option"), frame = Class.forName("java.lang.StackWalker$StackFrame");
            walker = type.getMethod("getInstance", option).invoke(null, option.getField("RETAIN_CLASS_REFERENCE").get(null));
            walk = type.getMethod("walk", Function.class);
            declaring = frame.getMethod("getDeclaringClass");
            method = frame.getMethod("getMethodName");
            file = frame.getMethod("getFileName");
        } catch (ReflectiveOperationException | RuntimeException old) {
            walker = null;
        }
        WALKER = walker;
        WALK = walk;
        CLASS = declaring;
        METHOD = method;
        FILE = file;
        say("S");
    }

    private final int id, turn, salt;
    private final boolean nullable;
    /** What the function says that it gives back, or null when nobody can tell. */
    private final Type type;
    private final String who;
    private final Object[] about;

    private Wrong(int id, boolean nullable, Type type, String who, int turn, int salt, Object[] about) {
        this.id = id;
        this.nullable = nullable;
        this.type = type;
        this.who = who;
        this.turn = turn;
        this.salt = salt;
        this.about = about;
    }

    private static final class Frame {
        Class<?> owner;
        String name, method, file;

        String place() {
            int dot = name.lastIndexOf('.');
            return (dot < 0 ? "" : name.substring(0, dot)) + "/" + file;
        }
    }

    // ---- Who asks

    /** Returns null when the shipped code calls one of its own functions. about holds the object and the arguments. */
    public static Wrong direct(int id, boolean nullable, Object... about) {
        Frame[] found = new Frame[2];
        StringBuilder who = new StringBuilder();
        String caller = walk(found, who);
        if (caller == null) return null;
        if (caller.isEmpty()) {
            say("U " + id);
            return null;
        }
        // load-Ab12Cd4: Kotlin hides that it takes or gives a value class, and what stands there is only what the class holds
        Type type = found[0].owner == null || found[0].method.indexOf('-') >= 0 ? null : typeOf(found[0].owner, found[0].method, about);
        int salt = id * 31;
        int[] left = {MARKED};
        for (int index = 0; index < about.length; index++) salt = salt * 31 + mark(about[index], 0, left);
        String test = who.toString(), last = asking(test), key = id + "/" + salt;
        int turn;
        synchronized (ASKED) {
            Map<String, Integer> asked = ASKED.computeIfAbsent(last, one -> new HashMap<>());
            Integer known = asked.get(key);
            turn = known == null ? asked.size() % 40 : known;
            asked.put(key, turn);
            String before = LAST.put(last, key);
            Object own = about.length > 0 ? about[0] : null, first = FIRST.putIfAbsent(last + " " + key, own == null ? key : own);
            // The same question again, after something else happened, or to a second object: the list before and after a call
            if (known != null && (!key.equals(before) || own != null && first != own)) say("R " + id + " " + test);
        }
        say((silent(type) ? "V " : "D ") + id + " " + test);
        return new Wrong(id, nullable, type, test, turn, salt & 0x7fffffff, about);
    }

    /** For a function whose result has no written type: what the last lines of the others do, with the type of what real gives back. */
    public static <T> T ask(int id, boolean nullable, Supplier<T> real, Object... about) {
        Wrong wrong = direct(id, nullable, about);
        if (wrong == null) return real.get();
        if (wrong.skips()) return wrong.nothing();
        T right;
        try {
            right = real.get();
        } catch (Throwable error) {
            return wrong.instead(error);
        }
        return wrong.other(right);
    }

    /** Returns null for a call from the shipped code, "" when nobody can tell, and the frames of the tests in who. The changed function comes back in found. */
    private static String walk(Frame[] found, StringBuilder who) {
        Function<Iterator<Frame>, String> look = frames -> {
            Frame own = null;
            boolean first = true;
            while (frames.hasNext()) {
                Frame frame = frames.next();
                if (frame.name.equals(Wrong.class.getName()) || frame.name.startsWith(Wrong.class.getName() + "$")) continue;
                if (own == null) {
                    found[0] = own = frame;
                    continue;
                }
                // f$default, access$f, the bridge of an override and what a class gets from its interface belong to the function. A changed one calls from its old inside, which has another name
                if (first && (frame.method.endsWith("$default") || frame.method.startsWith("access$") || frame.method.equals(own.method) && !TESTS.contains(frame.place()))) continue;
                first = false;
                if (frame.file == null) continue;
                String place = frame.place();
                if (TESTS.contains(place)) {
                    who.append(who.length() > 0 ? "|" : "").append((frame.name + "#" + frame.method).replace(' ', '\u00a0'));
                } else if (who.length() == 0 && SHIPPED.contains(place)) {
                    return null;
                }
            }
            return who.toString();
        };
        if (WALKER != null) {
            try {
                return (String) WALK.invoke(WALKER, (Function<Stream<?>, Object>) stream -> look.apply(frames(stream.iterator())));
            } catch (ReflectiveOperationException unusual) {
                who.setLength(0);
            }
        }
        List<Frame> all = new ArrayList<>();
        for (StackTraceElement one : new Throwable().getStackTrace()) {
            Frame frame = new Frame();
            frame.name = one.getClassName();
            frame.method = one.getMethodName();
            frame.file = one.getFileName();
            all.add(frame);
        }
        String caller = look.apply(all.iterator());
        if (caller != null && found[0] != null) {
            try {
                found[0].owner = Class.forName(found[0].name, false, Wrong.class.getClassLoader());
            } catch (ClassNotFoundException | LinkageError hidden) {
                found[0].owner = null;
            }
        }
        return caller;
    }

    private static Iterator<Frame> frames(Iterator<?> given) {
        return new Iterator<Frame>() {
            @Override public boolean hasNext() {
                return given.hasNext();
            }

            @Override public Frame next() {
                Object one = given.next();
                Frame frame = new Frame();
                try {
                    frame.owner = (Class<?>) CLASS.invoke(one);
                    frame.name = frame.owner.getName();
                    frame.method = (String) METHOD.invoke(one);
                    frame.file = (String) FILE.invoke(one);
                } catch (ReflectiveOperationException unusual) {
                    throw new IllegalStateException(unusual);
                }
                return frame;
            }
        };
    }

    /** Returns the test in which this happens. Behind it may stand a rule or a base class of the project. */
    private static String asking(String who) {
        String[] all = who.split("\\|");
        for (int index = all.length - 1; index >= 0; index--) if (NAMES.contains(all[index])) return all[index];
        return all[all.length - 1];
    }

    // ---- What a function gives back

    private static Method[] methods(Class<?> owner) {
        try {
            return owner.getDeclaredMethods();
        } catch (LinkageError incomplete) {
            return new Method[0];
        }
    }

    /** Whether a method can be called with an object and arguments like these. */
    private static boolean takes(Method one, Object[] about, int hidden) {
        List<Class<?>> wanted = new ArrayList<>(Arrays.asList(one.getParameterTypes()).subList(0, one.getParameterCount() - hidden));
        if (!Modifier.isStatic(one.getModifiers())) wanted.add(0, one.getDeclaringClass());
        if (wanted.size() != about.length) return false;
        for (int index = 0; index < about.length; index++) {
            Class<?> type = wanted.get(index);
            if (type.isPrimitive()) type = Array.get(Array.newInstance(type, 1), 0).getClass();
            if (about[index] == null ? wanted.get(index).isPrimitive() : !type.isInstance(about[index])) return false;
        }
        return true;
    }

    private static Type typeOf(Class<?> owner, String name, Object[] about) {
        Type found = null;
        for (Method one : methods(owner)) {
            if (one.isBridge() || !one.getName().equals(name)) continue;
            Type type = one.getGenericReturnType();
            Type[] given = one.getGenericParameterTypes();
            // A suspending function hands its result to its last parameter
            boolean suspends = given.length > 0 && raw(given[given.length - 1]) != null && raw(given[given.length - 1]).getName().equals("kotlin.coroutines.Continuation");
            if (!takes(one, about, suspends ? 1 : 0)) continue;
            if (suspends) {
                Type inner = given[given.length - 1] instanceof ParameterizedType ? ((ParameterizedType) given[given.length - 1]).getActualTypeArguments()[0] : null;
                type = inner instanceof WildcardType && ((WildcardType) inner).getLowerBounds().length > 0 ? ((WildcardType) inner).getLowerBounds()[0] : inner;
            }
            // Two functions of this name with other results: nobody knows which one this is
            if (found != null && !found.equals(type)) return null;
            found = type;
        }
        return found;
    }

    private static Class<?> raw(Type type) {
        return type instanceof Class ? (Class<?>) type : type instanceof ParameterizedType ? (Class<?>) ((ParameterizedType) type).getRawType() : null;
    }

    private static Type part(Type type, int index) {
        Type[] parts = type instanceof ParameterizedType ? ((ParameterizedType) type).getActualTypeArguments() : new Type[0];
        Type found = index < parts.length ? parts[index] : null;
        return found instanceof WildcardType ? ((WildcardType) found).getUpperBounds()[0] : found;
    }

    /** Whether the function is not even run this time. */
    public boolean skips() {
        if (silent(type)) return true;
        if (ROUND != 2) return false;
        if (nullable || blank() != NONE) return true;
        say("E " + id + " " + who);
        return false;
    }

    public <T> T nothing() {
        return give(nullable ? null : blank());
    }

    /** An empty result, but no 0: "never less than nothing" would still be true. It is the same one every time, so that two of them are no longer different. */
    private Object blank() {
        Object found = empty(type, 0);
        if (found instanceof Character) return '~';
        if (found instanceof Integer) return -7;
        if (found instanceof Long) return -7L;
        if (found instanceof Double) return -7.0;
        return found instanceof Float ? (Object) (-7f) : found;
    }

    /** Returns something else than the right result. In the third round only functions without a result do nothing. */
    public <T> T other(T value) {
        if (ROUND == 3) return value;
        if (nullable && value != null) return null;
        Object found = value == null ? something(type) : changed(value, raw(type), 0);
        if (found == NONE || found == null && !nullable || value != null && raw(type) != null && !fits(value, found)) {
            kept(value);
            return value;
        }
        return give(found);
    }

    private void kept(Object value) {
        say("K " + id + " " + who + " " + (value == null ? "" : value.getClass().getName().replace(' ', '_')));
        // In the second round the function does not run, and then this may be the right answer once more
        if (same(nullable ? null : blank(), value)) say("N " + id + " " + who);
    }

    private static boolean same(Object one, Object other) {
        try {
            return one == other || one != null && other != null && one.getClass() == other.getClass() && one.equals(other);
        } catch (RuntimeException unusual) {
            return false;
        }
    }

    private boolean fits(Object value, Object found) {
        Class<?> wanted = raw(type);
        return wanted.isPrimitive() || wanted.isInstance(found) || !wanted.isInstance(value) && value.getClass() == found.getClass();
    }

    /** Returns a result although the function failed, so that a test which waits for the error notices. */
    public <T> T instead(Throwable error) {
        if (ROUND == 3) Wrong.<RuntimeException>pass(error);
        String name = error.getClass().getName();
        boolean ofTheTest = error instanceof Error || name.startsWith("io.mockk.") || name.startsWith("org.mockito.") || name.contains("CancellationException");
        Object found = ofTheTest ? NONE : nullable ? null : blank();
        if (found == NONE) {
            if (!ofTheTest) kept(error);
            Wrong.<RuntimeException>pass(error);
        }
        return give(found);
    }

    @SuppressWarnings("unchecked")
    private static <E extends Throwable> void pass(Throwable error) throws E {
        throw (E) error;
    }

    @SuppressWarnings("unchecked")
    private static <T> T give(Object value) {
        return (T) value;
    }

    // ---- Other values

    private int step() {
        return 1 + salt % 997;
    }

    /** Returns something else of the same kind, or NONE. */
    private Object changed(Object value, Class<?> declared, int depth) {
        if (value instanceof Boolean) return !(Boolean) value;
        if (value instanceof String) return value + " ~" + Integer.toHexString(salt) + (depth == 0 ? given() : "");
        if (value instanceof Integer) return (Integer) value + step();
        if (value instanceof Long) return (Long) value + 2L * step();
        if (value instanceof Double) return ((Double) value).isNaN() || ((Double) value).isInfinite() ? (Object) 0.0 : (Object) ((Double) value + step());
        if (value instanceof Float) return ((Float) value).isNaN() || ((Float) value).isInfinite() ? (Object) 0f : (Object) ((Float) value + step());
        if (value instanceof Short) return (short) ((Short) value + step());
        if (value instanceof Byte) return (byte) ((Byte) value + 1 + salt % 97);
        if (value instanceof Character) return (char) ((Character) value + 1 + salt % 7);
        if (value instanceof BigDecimal) return ((BigDecimal) value).add(BigDecimal.valueOf(step()));
        if (value instanceof BigInteger) return ((BigInteger) value).add(BigInteger.valueOf(step()));
        if (value instanceof UUID) return new UUID(((UUID) value).getMostSignificantBits(), ((UUID) value).getLeastSignificantBits() + step());
        if (value instanceof Optional) return ((Optional<?>) value).isPresent() ? Optional.empty() : Optional.of(something(part(type, 0)));
        if (value instanceof java.time.Duration) return ((java.time.Duration) value).plusSeconds(step());
        if (value instanceof java.time.Instant) return ((java.time.Instant) value).plusSeconds(step());
        if (value instanceof java.time.LocalDate) return ((java.time.LocalDate) value).plusDays(step());
        if (value instanceof java.time.LocalDateTime) return ((java.time.LocalDateTime) value).plusSeconds(step());
        if (value instanceof java.time.ZonedDateTime) return ((java.time.ZonedDateTime) value).plusSeconds(step());
        if (value instanceof java.io.File) return new java.io.File(value + "~" + Integer.toHexString(salt));
        if (value instanceof java.util.concurrent.CompletableFuture) return ((java.util.concurrent.CompletableFuture<?>) value).thenApply(this::orSame);
        if (value.getClass().isArray()) return array(value);
        if (value instanceof List) return fewer(new ArrayList<>((List<?>) value), declared);
        if (value instanceof Set) return fewer(new LinkedHashSet<>((Set<?>) value), declared);
        if (value instanceof Map) return entries((Map<?, ?>) value, declared);
        if (value instanceof Enum) {
            Object[] all = ((Enum<?>) value).getDeclaringClass().getEnumConstants();
            return all.length < 2 ? NONE : all[(((Enum<?>) value).ordinal() + 1 + turn % (all.length - 1)) % all.length];
        }
        String name = value.getClass().getName();
        if (name.equals("kotlin.Result")) return result(value);
        Object stream = stream(value, declared);
        if (stream != null) return stream;
        Object sibling = depth == 0 ? sibling(declared, value.getClass()) : NONE;
        if (sibling != NONE) return sibling;
        return depth < 3 && holdsValues(value.getClass()) ? copy(value, depth) : NONE;
    }

    /** What went in comes out as well: "the password is not in it" would be true for any other text. */
    private String given() {
        StringBuilder found = new StringBuilder();
        for (Object one : about) if (one instanceof String && found.length() < 100000) found.append(' ').append(one);
        return found.toString();
    }

    private Object array(Object value) {
        int length = Array.getLength(value), wanted = length == 0 ? 1 + turn : length - 1 + (turn == 0 ? 0 : turn + 1);
        Object found = Array.newInstance(value.getClass().getComponentType(), wanted);
        System.arraycopy(value, 0, found, 0, Math.min(length, wanted));
        return found;
    }

    /** Takes the last element away. Of several answers in one test only the first gets no more than that, or two equal lists would still be equal. */
    private Object fewer(Collection<Object> found, Class<?> declared) {
        Object last = null, first = found.isEmpty() ? null : found.iterator().next();
        boolean empty = found.isEmpty();
        for (Object one : found) last = one;
        if (left(found, first)) return declared == null || declared.isInstance(found) ? found : NONE;
        if (empty) {
            Object more = something(part(type, 0));
            for (int index = 0; index <= turn; index++) found.add(more == NONE || found instanceof Set && index > 0 ? null : more);
        } else if (found instanceof List) {
            ((List<Object>) found).remove(found.size() - 1);
            for (int index = 0; turn > 0 && index <= turn; index++) found.add(first);
        } else {
            found.remove(last);
            if (turn > 0) found.add("neriguard " + turn);
        }
        return declared == null || declared.isInstance(found) ? found : NONE;
    }

    /** Puts back what a function took out of the list that it was given, for "the bad one is gone" would be true for a shorter list as well. */
    private boolean left(Collection<Object> found, Object first) {
        Class<?> kind = raw(part(type, 0));
        List<Object> more = new ArrayList<>();
        for (Object given : about) {
            if (!(given instanceof Collection) || ((Collection<?>) given).size() > 100000) continue;
            for (Object one : ((Collection<?>) given).toArray())
                if (one != null && !found.contains(one) && (first != null ? first.getClass() == one.getClass() : kind != null && kind != Object.class && kind.isInstance(one))) more.add(one);
        }
        for (int index = 0; index <= (more.isEmpty() ? -1 : turn); index++) found.addAll(more);
        return !more.isEmpty();
    }

    private Object entries(Map<?, ?> value, Class<?> declared) {
        Map<Object, Object> found = new LinkedHashMap<>(value);
        Object last = null;
        for (Object one : found.keySet()) last = one;
        if (found.isEmpty()) found.put(null, null);
        else found.remove(last);
        if (turn > 0) found.put("neriguard " + turn, null);
        return declared == null || declared.isInstance(found) ? found : NONE;
    }

    /** kotlin.Result: a success becomes a failure and the other way round. */
    private Object result(Object value) {
        try {
            Field held = value.getClass().getDeclaredField("value");
            held.setAccessible(true);
            Class<?> failure = Class.forName("kotlin.Result$Failure");
            Object found = bare(value.getClass());
            if (found == NONE) return NONE;
            held.set(found, failure.isInstance(held.get(value)) ? null : failure.getConstructor(Throwable.class).newInstance(failure()));
            return found;
        } catch (ReflectiveOperationException | RuntimeException unusual) {
            return NONE;
        }
    }

    /** Two errors are never equal, so the same question has to get the same one. */
    private Throwable failure() {
        synchronized (FAILURES) {
            return FAILURES.computeIfAbsent(salt, one -> new IllegalStateException("NeriGuard: a wrong answer"));
        }
    }

    /** Changes every value that comes out of a flow, and leaves the first one of a sequence out. Returns null for anything else. */
    private Object stream(Object value, Class<?> declared) {
        Class<?> flow = known("kotlinx.coroutines.flow.Flow"), sequence = known("kotlin.sequences.Sequence");
        boolean flows = flow != null && flow.isInstance(value);
        if (!flows && (sequence == null || !sequence.isInstance(value)) || declared != null && !declared.isInterface()) return null;
        Set<Class<?>> faces = new LinkedHashSet<>();
        for (Class<?> one = value.getClass(); one != null; one = one.getSuperclass()) collect(one, faces);
        InvocationHandler answer = (proxy, method, arguments) -> {
            Object[] given = arguments == null ? new Object[0] : arguments;
            if (method.getDeclaringClass() == Object.class && method.getName().equals("equals")) return proxy == given[0];
            if (flows && method.getName().equals("collect")) {
                Object to = given[0];
                Class<?> collector = Class.forName("kotlinx.coroutines.flow.FlowCollector");
                given = given.clone();
                given[0] = Proxy.newProxyInstance(collector.getClassLoader(), new Class<?>[] {collector}, (inner, emit, values) -> {
                    Object[] passed = values == null ? new Object[0] : values.clone();
                    if (emit.getName().equals("emit")) passed[0] = orSame(passed[0]);
                    return call(emit, to, passed);
                });
                return call(method, value, given);
            }
            Object found = call(method, value, given);
            if (method.getName().equals("getValue")) return orSame(found);
            if (method.getName().equals("iterator") && found instanceof Iterator) {
                Iterator<?> all = (Iterator<?>) found;
                if (all.hasNext()) {
                    all.next();
                    return all;
                }
                return Arrays.asList((Object) null).iterator();
            }
            return found;
        };
        try {
            return Proxy.newProxyInstance(value.getClass().getClassLoader(), faces.toArray(new Class<?>[0]), answer);
        } catch (RuntimeException hidden) {
            return NONE;
        }
    }

    private Object orSame(Object value) {
        Object found = value == null ? something(part(type, 0)) : changed(value, null, 1);
        if (found == NONE) kept(value);
        return found == NONE ? value : found;
    }

    private static void collect(Class<?> type, Set<Class<?>> faces) {
        for (Class<?> one : type.getInterfaces()) {
            if (Modifier.isPublic(one.getModifiers())) faces.add(one);
            else collect(one, faces);
        }
    }

    private static Object call(Method method, Object target, Object[] given) throws Throwable {
        try {
            method.setAccessible(true);
            return method.invoke(target, given);
        } catch (InvocationTargetException error) {
            throw error.getCause();
        }
    }

    private static Class<?> known(String name) {
        try {
            return Class.forName(name, false, Wrong.class.getClassLoader());
        } catch (ClassNotFoundException | LinkageError missing) {
            return null;
        }
    }

    /** Returns another kind of a sealed type: Loading instead of Loaded. */
    private Object sibling(Class<?> declared, Class<?> own) {
        if (declared == null || !Modifier.isAbstract(declared.getModifiers()) || declared.isPrimitive() || declared.isArray()) return NONE;
        try {
            for (Class<?> one : declared.getDeclaredClasses()) {
                if (one == own || !declared.isAssignableFrom(one) || Modifier.isAbstract(one.getModifiers())) continue;
                Object found = single(one);
                if (found == NONE && holdsValues(one)) found = hollow(one, 0);
                if (found != NONE) return found;
            }
        } catch (LinkageError incomplete) {
            return NONE;
        }
        return NONE;
    }

    private static Object single(Class<?> type) {
        try {
            Field only = type.getDeclaredField("INSTANCE");
            only.setAccessible(true);
            return only.getType() == type && Modifier.isStatic(only.getModifiers()) ? only.get(null) : NONE;
        } catch (ReflectiveOperationException | RuntimeException none) {
            return NONE;
        }
    }

    /** Whether objects of a class are nothing but their values: data classes, records and whatever says itself when two of them are equal. */
    private static boolean holdsValues(Class<?> type) {
        String name = type.getName();
        if (name.equals("kotlin.Pair") || name.equals("kotlin.Triple") || name.equals("kotlin.time.Duration")) return true;
        if (foreign(name) || type.isInterface() || type.isArray() || Modifier.isAbstract(type.getModifiers()) || Collection.class.isAssignableFrom(type) || single(type) != NONE) return false;
        for (Method one : methods(type)) if (one.getName().equals("equals") && one.getParameterCount() == 1 && one.getParameterTypes()[0] == Object.class) return true;
        return false;
    }

    private static boolean foreign(String name) {
        for (String one : new String[] {"java.", "javax.", "jdk.", "sun.", "kotlin.", "kotlinx.", "android.", "androidx."}) if (name.startsWith(one)) return true;
        return false;
    }

    private static List<Field> fields(Class<?> type) {
        List<Field> found = new ArrayList<>();
        for (Class<?> one = type; one != null && one != Object.class; one = one.getSuperclass())
            for (Field field : one.getDeclaredFields()) if (!Modifier.isStatic(field.getModifiers())) found.add(field);
        return found;
    }

    private static boolean record(Class<?> type) {
        return type.getSuperclass() != null && type.getSuperclass().getName().equals("java.lang.Record");
    }

    private Object copy(Object value, int depth) {
        try {
            List<Field> fields = fields(value.getClass());
            Object[] values = new Object[fields.size()];
            boolean any = false;
            for (int index = 0; index < values.length; index++) {
                Field field = fields.get(index);
                field.setAccessible(true);
                Object was = field.get(value), now = was == null ? NONE : changed(was, field.getType().isPrimitive() ? null : field.getType(), depth + 1);
                boolean fits = now != NONE && now != null && (field.getType().isPrimitive() || field.getType().isInstance(now));
                any |= fits;
                values[index] = fits ? now : was;
            }
            return any ? make(value.getClass(), fields, values) : NONE;
        } catch (ReflectiveOperationException | RuntimeException unusual) {
            return NONE;
        }
    }

    private Object hollow(Class<?> type, int depth) {
        try {
            List<Field> fields = fields(type);
            Object[] values = new Object[fields.size()];
            for (int index = 0; index < values.length; index++) {
                Object found = depth < 3 ? empty(fields.get(index).getGenericType(), depth + 1) : NONE;
                values[index] = found == NONE ? null : found;
            }
            return make(type, fields, values);
        } catch (ReflectiveOperationException | RuntimeException unusual) {
            return NONE;
        }
    }

    private static Object make(Class<?> type, List<Field> fields, Object[] values) throws ReflectiveOperationException {
        if (record(type)) {
            for (Constructor<?> one : type.getDeclaredConstructors()) {
                if (one.getParameterCount() == values.length) {
                    one.setAccessible(true);
                    return one.newInstance(values);
                }
            }
            return NONE;
        }
        Object found = bare(type);
        for (int index = 0; found != NONE && index < values.length; index++) {
            Field field = fields.get(index);
            field.setAccessible(true);
            if (values[index] != null) field.set(found, values[index]);
        }
        return found;
    }

    /** Returns an object that no constructor has seen: a check in the constructor may refuse the wrong values. */
    private static Object bare(Class<?> type) {
        try {
            Class<?> unsafe = Class.forName("sun.misc.Unsafe");
            Field only = unsafe.getDeclaredField("theUnsafe");
            only.setAccessible(true);
            return unsafe.getMethod("allocateInstance", Class.class).invoke(only.get(null), type);
        } catch (ReflectiveOperationException | RuntimeException unusual) {
            return NONE;
        }
    }

    /** Returns what a function of this type gives back when it has done nothing, or NONE. */
    private Object empty(Type wanted, int depth) {
        Class<?> type = raw(wanted);
        if (type == null || type == Object.class) return NONE;
        if (type == void.class) return null;
        if (unit(type)) return single(type);
        if (job(type)) return done();
        if (type == java.util.concurrent.CompletableFuture.class) return java.util.concurrent.CompletableFuture.completedFuture(null);
        if (type == boolean.class || type == Boolean.class) return false;
        if (type == int.class || type == Integer.class) return 0;
        if (type == long.class || type == Long.class) return 0L;
        if (type == double.class || type == Double.class) return 0.0;
        if (type == float.class || type == Float.class) return 0f;
        if (type == short.class || type == Short.class) return (short) 0;
        if (type == byte.class || type == Byte.class) return (byte) 0;
        if (type == char.class || type == Character.class) return '\0';
        if (type == String.class || type == CharSequence.class) return "";
        if (type == BigDecimal.class) return BigDecimal.ZERO;
        if (type == BigInteger.class) return BigInteger.ZERO;
        if (type == Optional.class) return Optional.empty();
        if (type.isArray()) return Array.newInstance(type.getComponentType(), 0);
        if (Iterable.class.isAssignableFrom(type) && type.isAssignableFrom(ArrayList.class)) return new ArrayList<>();
        if (Iterable.class.isAssignableFrom(type) && type.isAssignableFrom(LinkedHashSet.class)) return new LinkedHashSet<>();
        if (Map.class.isAssignableFrom(type) && type.isAssignableFrom(LinkedHashMap.class)) return new LinkedHashMap<>();
        if (type.getName().equals("kotlinx.coroutines.flow.Flow")) return made("kotlinx.coroutines.flow.FlowKt", "emptyFlow");
        if (type.getName().equals("kotlin.sequences.Sequence")) return made("kotlin.sequences.SequencesKt", "emptySequence");
        if (type.isEnum()) return type.getEnumConstants().length > 0 ? type.getEnumConstants()[0] : NONE;
        if (holdsValues(type)) return hollow(type, depth);
        return depth == 0 ? sibling(type, null) : NONE;
    }

    /** Whether a function only does something and has no answer. */
    private static boolean silent(Type type) {
        return raw(type) == void.class || unit(type) || job(type);
    }

    /** What launch { } gives back only says when the work is done. */
    private static boolean job(Type type) {
        return raw(type) != null && raw(type).getName().equals("kotlinx.coroutines.Job");
    }

    private static Object done() {
        try {
            Object job = Class.forName("kotlinx.coroutines.JobKt").getMethod("Job", known("kotlinx.coroutines.Job")).invoke(null, (Object) null);
            known("kotlinx.coroutines.CompletableJob").getMethod("complete").invoke(job);
            return job;
        } catch (ReflectiveOperationException | RuntimeException | LinkageError unusual) {
            return NONE;
        }
    }

    private static boolean unit(Type type) {
        return raw(type) != null && raw(type).getName().equals("kotlin.Unit");
    }

    /** Returns something that is not empty, for a function that gave nothing back. */
    private Object something(Type wanted) {
        Class<?> type = raw(wanted);
        if (type == null) return NONE;
        Object found = empty(wanted, 0);
        if (found == null || found == NONE) return NONE;
        Object more = type.isPrimitive() || found instanceof Number || found instanceof String || found instanceof Boolean || found instanceof Character ? changed(found, null, 0) : NONE;
        return more == NONE ? found : more;
    }

    private static Object made(String owner, String name) {
        try {
            return Class.forName(owner).getMethod(name).invoke(null);
        } catch (ReflectiveOperationException | LinkageError missing) {
            return NONE;
        }
    }

    // ---- What was asked, and by whom

    /**
     * Two calls with the same object and the same arguments get the same wrong answer, any other two do not. Two objects of the project are the same
     * when everything inside is. An object from somewhere else, for example a lock or a flow, is only the same as itself.
     */
    private static int mark(Object value, int depth, int[] left) {
        if (value == null) return 0;
        if (value instanceof String || value instanceof Number || value instanceof Boolean || value instanceof Character) return value.hashCode();
        if (value instanceof Enum) return ((Enum<?>) value).name().hashCode();
        String name = value.getClass().getName();
        int found = name.hashCode();
        try {
            if (depth < 4 && name.startsWith("java.") && (value instanceof Collection || value instanceof Map)) {
                Object[] all = (value instanceof Map ? ((Map<?, ?>) value).entrySet() : (Collection<?>) value).toArray();
                int sum = 0;
                for (Object one : all) {
                    int own = one instanceof Map.Entry ? mark(((Map.Entry<?, ?>) one).getKey(), depth + 1, left) * 31 + mark(((Map.Entry<?, ?>) one).getValue(), depth + 1, left) : mark(one, depth + 1, left);
                    sum = value instanceof List ? sum * 31 + own : sum + own;
                }
                return found * 31 + sum;
            }
            if (depth < 4 && value.getClass().isArray()) {
                for (int index = 0; index < Array.getLength(value) && --left[0] > 0; index++) found = found * 31 + mark(Array.get(value, index), depth + 1, left);
                return found;
            }
            List<Field> fields = fields(value.getClass());
            left[0] -= fields.size() + 1;
            if (fields.isEmpty()) return found;
            if (depth < 4 && left[0] > 0 && (!foreign(name) || holdsValues(value.getClass()))) {
                for (Field field : fields) {
                    field.setAccessible(true);
                    found = found * 31 + mark(field.get(value), depth + 1, left);
                }
                return found;
            }
        } catch (ReflectiveOperationException | RuntimeException | LinkageError hidden) {
            // Its place in the order of appearance has to do
        }
        synchronized (SEEN) {
            return found * 31 + SEEN.computeIfAbsent(value, one -> SEEN.size() + 1);
        }
    }

    private static Set<String> lines(String name) {
        try {
            return new HashSet<>(Files.readAllLines(Paths.get(FOLDER, name), StandardCharsets.UTF_8));
        } catch (java.io.IOException missing) {
            return new HashSet<>();
        }
    }

    /** Several processes may write at once, so every line is one write at the end of the file. */
    private static void say(String line) {
        synchronized (SAID) {
            if (SAID.size() > 50000 || !SAID.add(line)) return;
            try (OutputStream out = new FileOutputStream(Paths.get(FOLDER, "asked-" + ROUND).toFile(), true)) {
                out.write((line + "\n").getBytes(StandardCharsets.UTF_8));
            } catch (java.io.IOException gone) {
                // Without the line nobody claims that this ran
            }
        }
    }
}
