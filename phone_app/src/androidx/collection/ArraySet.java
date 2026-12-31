package androidx.collection;

/** The one class of androidx the tunnel library asks for: an ordinary set does the same. */
public class ArraySet<E> extends java.util.HashSet<E> {
    public ArraySet() { }
    public ArraySet(java.util.Collection<? extends E> all) { super(all); }
}
