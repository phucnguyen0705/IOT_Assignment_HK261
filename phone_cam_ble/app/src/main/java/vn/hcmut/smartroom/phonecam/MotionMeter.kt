package vn.hcmut.smartroom.phonecam

import androidx.camera.core.ImageProxy
import kotlin.math.abs

/**
 * Chức năng 1 trên điện thoại: mức chuyển động cam_motion.
 * Cùng công thức với Gateway (camera.py `_motion`): ảnh xám thu nhỏ 64x48, trung bình |ảnh này − ảnh trước| (0..255),
 * nên mô hình TinyML PRESENCE trên mạch dùng được ngay, không cần huấn luyện lại.
 */
class MotionMeter(private val w: Int = 64, private val h: Int = 48) {
    private var prev: FloatArray? = null

    /** Trả null ở ảnh đầu tiên (chưa có ảnh trước để so). */
    fun update(image: ImageProxy): Float? {
        val cur = downsampleLuma(image)
        val p = prev
        prev = cur
        if (p == null) return null
        var sum = 0f
        for (i in cur.indices) sum += abs(cur[i] - p[i])
        return sum / cur.size
    }

    fun reset() {
        prev = null
    }

    /** Lấy kênh Y (độ sáng) của YUV_420_888, gộp khối thành w x h. */
    private fun downsampleLuma(image: ImageProxy): FloatArray {
        val plane = image.planes[0]
        val buf = plane.buffer
        val rowStride = plane.rowStride
        val pixStride = plane.pixelStride
        val bw = image.width / w
        val bh = image.height / h
        val step = 2                         // lấy mẫu thưa trong khối cho nhanh
        val out = FloatArray(w * h)
        for (by in 0 until h) {
            for (bx in 0 until w) {
                var s = 0
                var n = 0
                var y = by * bh
                while (y < (by + 1) * bh) {
                    val row = y * rowStride
                    var x = bx * bw
                    while (x < (bx + 1) * bw) {
                        s += buf.get(row + x * pixStride).toInt() and 0xFF
                        n++
                        x += step
                    }
                    y += step
                }
                out[by * w + bx] = if (n > 0) s.toFloat() / n else 0f
            }
        }
        return out
    }
}
