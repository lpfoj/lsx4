package app.lsx4.android;


final class RibbonScrollPhysics {
    static float releaseTarget(float position, float itemsPerSecond) {
        float travel = Math.max(-2f, Math.min(2f, itemsPerSecond * .12f));
        return position + travel;
    }
    static float step(float position, float target, float dt) {
        if (dt <= 0) return position;
        float delta = (target - position) * (1f - (float) Math.exp(-dt * 7f));
        float maximum = 5f * dt;
        return position + Math.max(-maximum, Math.min(maximum, delta));
    }
}
