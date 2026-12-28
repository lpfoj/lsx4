package com.swordfish.libretrodroid;

public final class RetroException extends RuntimeException {
    public final int errorCode;
    public RetroException(int errorCode) { super("Retro core error " + errorCode); this.errorCode = errorCode; }
}
