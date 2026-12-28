package com.swordfish.libretrodroid;

public final class DetachedVirtualFile {
    private final String virtualPath;
    private final int fileDescriptor;
    public DetachedVirtualFile(String path, int fd) { virtualPath = path; fileDescriptor = fd; }
    public String getVirtualPath() { return virtualPath; }
    public int getFileDescriptor() { return fileDescriptor; }
}
