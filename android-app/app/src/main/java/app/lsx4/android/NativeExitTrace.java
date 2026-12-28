package app.lsx4.android;

import java.io.EOFException;
import java.io.BufferedInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;




final class NativeExitTrace {
    static final class Frame {
        final String module, buildId;
        final long relativePc;
        Frame(String module, String buildId, long pc) {
            this.module = module; this.buildId = buildId; this.relativePc = pc;
        }
        StackTraceElement stack() {
            return new StackTraceElement("native." + module, "pc_" + Long.toUnsignedString(relativePc,16),
                    "build_" + buildId, -1);
        }
    }

    static List<Frame> read(InputStream stream) throws IOException {
        final int limit = 8 * 1024 * 1024;



        InputStream replay = stream.markSupported() ? stream : new BufferedInputStream(stream);
        replay.mark(limit + 1);
        Reader header = new Reader(replay, limit);
        long crashTid = -1;
        for (int tag; (tag = header.tag()) != 0;) {
            if (tag == 48) crashTid = header.number();
            else header.skip(tag);
        }
        if (crashTid < 0) return new ArrayList<>();
        replay.reset();
        Reader root = new Reader(replay, limit);
        for (int tag; (tag = root.tag()) != 0;) {
            if (tag == 130) {
                Reader entry = root.message();
                long tid = -2;
                List<Frame> frames = new ArrayList<>();
                for (int item; (item = entry.tag()) != 0;) {
                    if (item == 8) tid = entry.number();
                    else if (item == 18) {
                        Reader thread = entry.message();
                        for (int field; (field = thread.tag()) != 0;) {
                            if (field == 34 && frames.size() < 48) frames.add(frame(thread.message()));
                            else thread.skip(field);
                        }
                    } else entry.skip(item);
                }
                if (tid == crashTid && !frames.isEmpty()) return frames;
            } else root.skip(tag);
        }
        return new ArrayList<>();
    }

    private static Frame frame(Reader reader) throws IOException {
        long pc = 0;
        String module = "unknown", build = "unknown";
        for (int tag; (tag = reader.tag()) != 0;) {
            if (tag == 8) pc = reader.number();
            else if (tag == 50) {
                String path = reader.text(512);
                if (path.endsWith(" (deleted)")) path = path.substring(0, path.length() - 10);
                String name = path.substring(Math.max(path.lastIndexOf('/'),path.lastIndexOf('\\'))+1);
                if (name.matches("(?:lib[a-zA-Z0-9_.+-]{1,96}|vulkan\\.[a-zA-Z0-9_.+-]{1,96})\\.so")) module = name;
                else if (path.contains("FEXMem")) module = "FEXMem";
            } else if (tag == 66) {
                String value = reader.text(128);
                if (value.matches("[a-fA-F0-9]{8,128}")) build = value.toLowerCase(java.util.Locale.ROOT);
            } else reader.skip(tag);
        }
        return new Frame(module, build, pc);
    }

    private static final class Reader {
        final InputStream stream;
        final Reader parent;
        long remaining;
        Reader(InputStream stream,long length) {this.stream=stream;this.parent=null;remaining=length;}
        Reader(Reader parent,long length) {this.stream=parent.stream;this.parent=parent;remaining=length;}
        int byteValue() throws IOException {
            if (remaining == 0) return -1;
            int value = parent == null ? stream.read() : parent.byteValue();
            if (value < 0) return -1;
            remaining--;return value;
        }
        int tag() throws IOException {
            if (remaining == 0) return 0;
            int first=byteValue();
            if(first<0){if(parent!=null)throw new EOFException();return 0;}
            long value=varint(first);
            if(value==0 || value>Integer.MAX_VALUE)throw new IOException("invalid protobuf tag");
            return (int)value;
        }
        long number() throws IOException {int first=byteValue();if(first<0)throw new EOFException();return varint(first);}
        long varint(int first) throws IOException {
            long result=first&127;
            if((first&128)==0)return result;
            for(int shift=7;shift<=63;shift+=7){
                int next=byteValue();if(next<0)throw new EOFException();
                if(shift==63 && (next&254)!=0)throw new IOException("varint overflow");
                result|=(long)(next&127)<<shift;
                if((next&128)==0)return result;
            }
            throw new IOException("unterminated varint");
        }
        long length() throws IOException {
            long size=number();if(size<0 || size>remaining)throw new IOException("bounded protobuf length");
            return size;
        }
        Reader message() throws IOException {return new Reader(this,length());}
        String text(int limit) throws IOException {
            long size=length();
            if(size>limit){discard(size);return "";}
            byte[] bytes=new byte[(int)size];
            for(int i=0;i<bytes.length;i++){int value=byteValue();if(value<0)throw new EOFException();bytes[i]=(byte)value;}
            return new String(bytes,StandardCharsets.UTF_8);
        }
        void discard(long count) throws IOException {
            if(count<0 || count>remaining)throw new IOException("invalid skip");
            for(long i=0;i<count;i++)if(byteValue()<0)throw new EOFException();
        }
        void skip(int tag) throws IOException {
            switch(tag&7){
                case 0:number();return;
                case 1:discard(8);return;
                case 2:discard(length());return;
                case 5:discard(4);return;
                default:throw new IOException("unsupported protobuf wire type");
            }
        }
    }
    private NativeExitTrace() { }
}
