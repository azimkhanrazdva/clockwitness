import java.time.Instant;
import java.time.ZoneId;

/** Prints what this Java thinks the time in Almaty is. CI compares it with what `clockwitness scan` says. */
class Offset {
    public static void main(String[] arguments) {
        System.out.println(ZoneId.of("Asia/Almaty").getRules().getOffset(Instant.now()));
    }
}
