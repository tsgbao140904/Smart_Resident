import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.nio.charset.StandardCharsets;
import java.util.stream.Collectors;

import vn.pipeline.Annotation;
import vn.pipeline.Sentence;
import vn.pipeline.VnCoreNLP;

public class SegmentStream {
    public static void main(String[] args) throws Exception {
        VnCoreNLP pipeline = new VnCoreNLP(new String[]{"wseg"});
        BufferedReader reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        BufferedWriter writer = new BufferedWriter(new OutputStreamWriter(System.out, StandardCharsets.UTF_8));
        writer.write("__READY__");
        writer.newLine();
        writer.flush();

        String line;
        while ((line = reader.readLine()) != null) {
            if ("__EXIT__".equals(line)) {
                break;
            }
            if (line.trim().isEmpty()) {
                writer.write("__SEG__:");
                writer.newLine();
                writer.flush();
                continue;
            }
            Annotation annotation = new Annotation(line);
            pipeline.annotate(annotation);
            String segmented = annotation.getSentences().stream()
                    .map(Sentence::getWordSegmentedSentence)
                    .collect(Collectors.joining(" "));
            writer.write("__SEG__:" + segmented);
            writer.newLine();
            writer.flush();
        }
    }
}
