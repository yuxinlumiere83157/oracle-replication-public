// FRESH-PROBE-EXEC runner (our own code; compiled and run only inside the network-less oracle-fresh-* container).
// Usage: java -cp <test classes>:<deps>:<runner> FreshRunner <out.jsonl> <top-level test class> <method>[,<method>...]
// Selects every declared method of that name in the test class or its nested classes, runs them with the JUnit
// Platform Launcher and writes one JSON line per finished test invocation (and per failed container): status,
// throwable class, whether it is an AssertionError, message, and the stack frames that belong to the test class.
import java.io.FileOutputStream;
import java.io.OutputStreamWriter;
import java.io.PrintWriter;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

import org.junit.platform.engine.DiscoverySelector;
import org.junit.platform.engine.TestExecutionResult;
import org.junit.platform.engine.discovery.DiscoverySelectors;
import org.junit.platform.launcher.Launcher;
import org.junit.platform.launcher.LauncherDiscoveryRequest;
import org.junit.platform.launcher.TestExecutionListener;
import org.junit.platform.launcher.TestIdentifier;
import org.junit.platform.launcher.core.LauncherDiscoveryRequestBuilder;
import org.junit.platform.launcher.core.LauncherFactory;

public final class FreshRunner {
    private static PrintWriter out;
    private static String top;

    public static void main(String[] a) throws Exception {
        out = new PrintWriter(new OutputStreamWriter(new FileOutputStream(a[0]), StandardCharsets.UTF_8), true);
        top = a[1];
        ClassLoader cl = Thread.currentThread().getContextClassLoader();
        Class<?> t = Class.forName(top, false, cl);
        List<DiscoverySelector> sels = new ArrayList<>();
        List<String> found = new ArrayList<>();
        List<String> missing = new ArrayList<>();
        for (String name : a[2].split(",")) {
            boolean hit = false;
            for (Class<?> c : family(t)) {
                for (Method m : c.getDeclaredMethods()) {
                    if (m.isSynthetic() || !m.getName().equals(name)) {
                        continue;
                    }
                    List<Class<?>> enc = enclosing(c);
                    if (enc.isEmpty()) {
                        sels.add(DiscoverySelectors.selectMethod(c, m));
                    } else {
                        sels.add(DiscoverySelectors.selectNestedMethod(enc, c, m.getName(), params(m)));
                    }
                    found.add(c.getName() + "#" + name);
                    hit = true;
                }
            }
            if (!hit) {
                missing.add(name);
            }
        }
        if (!sels.isEmpty()) {
            Launcher launcher = LauncherFactory.create();
            LauncherDiscoveryRequest req = LauncherDiscoveryRequestBuilder.request().selectors(sels).build();
            launcher.execute(req, new TestExecutionListener() {
                @Override
                public void executionSkipped(TestIdentifier id, String reason) {
                    emit(id, "SKIPPED", null);
                }

                @Override
                public void executionFinished(TestIdentifier id, TestExecutionResult r) {
                    emit(id, r.getStatus().name(), r.getThrowable().orElse(null));
                }
            });
        }
        out.println("{\"kind\":\"summary\",\"found\":" + arr(found) + ",\"missing\":" + arr(missing) + "}");
        out.close();
    }

    private static List<Class<?>> family(Class<?> c) {
        List<Class<?>> l = new ArrayList<>();
        l.add(c);
        for (Class<?> n : c.getDeclaredClasses()) {
            l.addAll(family(n));
        }
        return l;
    }

    private static List<Class<?>> enclosing(Class<?> c) {
        List<Class<?>> l = new ArrayList<>();
        if (!c.isMemberClass() || Modifier.isStatic(c.getModifiers())) {
            return l;
        }
        for (Class<?> e = c.getEnclosingClass(); e != null; e = e.getEnclosingClass()) {
            l.add(e);
        }
        Collections.reverse(l);
        return l;
    }

    private static String params(Method m) {
        StringBuilder b = new StringBuilder();
        for (Class<?> p : m.getParameterTypes()) {
            if (b.length() > 0) {
                b.append(',');
            }
            b.append(p.getTypeName());
        }
        return b.toString();
    }

    private static synchronized void emit(TestIdentifier id, String status, Throwable th) {
        boolean test = id.isTest();
        if (!test && th == null && !"SKIPPED".equals(status)) {
            return;
        }
        StringBuilder b = new StringBuilder("{");
        b.append("\"kind\":").append(q(test ? "test" : "container"));
        b.append(",\"id\":").append(q(id.getUniqueId()));
        b.append(",\"name\":").append(q(id.getDisplayName()));
        b.append(",\"status\":").append(q(status));
        if (th != null) {
            b.append(",\"throwable\":").append(q(th.getClass().getName()));
            b.append(",\"assertion_error\":").append(th instanceof AssertionError);
            String msg = String.valueOf(th.getMessage());
            b.append(",\"message\":").append(q(msg.length() > 600 ? msg.substring(0, 600) : msg));
            List<String> causes = new ArrayList<>();
            for (Throwable c = th.getCause(); c != null && causes.size() < 5; c = c.getCause()) {
                causes.add(c.getClass().getName());
            }
            b.append(",\"causes\":").append(arr(causes));
            b.append(",\"frames\":[");
            boolean first = true;
            StackTraceElement[] st = th.getStackTrace();
            for (StackTraceElement e : st) {
                String cn = e.getClassName();
                if (cn.equals(top) || cn.startsWith(top + "$")) {
                    if (!first) {
                        b.append(',');
                    }
                    first = false;
                    b.append('[').append(q(cn)).append(',').append(q(e.getMethodName())).append(',')
                            .append(q(String.valueOf(e.getFileName()))).append(',').append(e.getLineNumber()).append(']');
                }
            }
            b.append("],\"top_frames\":[");
            for (int i = 0; i < Math.min(6, st.length); i++) {
                if (i > 0) {
                    b.append(',');
                }
                b.append(q(st[i].toString()));
            }
            b.append(']');
        }
        b.append('}');
        out.println(b);
    }

    private static String arr(List<String> l) {
        StringBuilder b = new StringBuilder("[");
        for (int i = 0; i < l.size(); i++) {
            if (i > 0) {
                b.append(',');
            }
            b.append(q(l.get(i)));
        }
        return b.append(']').toString();
    }

    private static String q(String s) {
        StringBuilder b = new StringBuilder("\"");
        for (char ch : s.toCharArray()) {
            switch (ch) {
                case '"': b.append("\\\""); break;
                case '\\': b.append("\\\\"); break;
                case '\n': b.append("\\n"); break;
                case '\r': b.append("\\r"); break;
                case '\t': b.append("\\t"); break;
                default:
                    if (ch < 0x20) {
                        b.append(String.format("\\u%04x", (int) ch));
                    } else {
                        b.append(ch);
                    }
            }
        }
        return b.append('"').toString();
    }
}
