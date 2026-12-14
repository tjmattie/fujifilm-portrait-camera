"""CPU-only processing for the mirrored HDMI preview."""

import cv2
import numpy as np


class PortraitEffects:
    def __init__(self):
        self.lift = None
        self._blur_shape = None
        self._alpha = None
        self._inverse = None
        self._blur = None

    def apply(self, frame, face, strength, margin, fade, touchup, light):
        """Blend effects into one BGR image. Face is a tracked YuNet box and landmarks."""
        if face is None:
            return frame
        h, w = frame.shape[:2]
        x, y, fw, fh = map(float, face[:4])
        if strength:
            shape = (h, w, frame.dtype)
            if self._blur_shape != shape:
                self._blur_shape = shape
                self._alpha = np.empty((h, w), dtype=np.float32)
                self._inverse = np.empty((h, w), dtype=np.float32)
                self._blur = np.empty_like(frame)
            # Give the neck more vertical room without flaring the sides.
            # The two half-ellipses share their width and tangent at the face.
            yy, xx = np.ogrid[:h:8, :w:8]
            dx = (xx.astype(np.float32) + 4 - x - .5*fw) / fw
            dy = (yy.astype(np.float32) + 4 - y - .5*fh) / fw
            rx = .61 + margin/100
            ry = .5*fh/fw + .32 + margin/100
            dy = np.where(dy > 0, dy/(ry+.40), dy/ry)
            distance = np.sqrt((dx/rx)**2 + dy*dy)
            alpha = np.clip((distance - 1) * rx * (100/fade), 0, 1)
            cv2.resize(alpha*alpha*(3-2*alpha), (w, h), dst=self._alpha)
            sigma = strength*h/1080
            factor = min(8, max(1, round(sigma/2.5)))
            small = cv2.resize(frame, (w//factor, h//factor), interpolation=cv2.INTER_LINEAR)
            blurred = cv2.GaussianBlur(small, (0, 0), sigma/factor)
            cv2.resize(blurred, (w, h), dst=self._blur)
            np.subtract(1, self._alpha, out=self._inverse)
            cv2.blendLinear(frame, self._blur, self._inverse, self._alpha, dst=frame)

        if not light:
            self.lift = None
        if not light and not touchup:
            return frame
        # Let the fill light fall off beyond the face instead of forming a rim
        # across the forehead and chin. Keep the skin mask inside the face.
        x0, y0 = max(0, int(x-.26*fw)), max(0, int(y-.26*fh))
        patch = frame[y0:min(h, int(y+1.27*fh)), x0:min(w, int(x+1.26*fw))]
        if not patch.size:
            return frame
        ph, pw = patch.shape[:2]
        # Measure on a small patch, but preserve the full resolution original.
        sample = cv2.resize(patch, (128, 128), interpolation=cv2.INTER_AREA)
        ycc = cv2.cvtColor(sample, cv2.COLOR_BGR2YCrCb)
        yy, xx = np.ogrid[:128, :128]
        nx = (xx.astype(np.float32)*pw/128 + x0-x) / fw
        ny = (yy.astype(np.float32)*ph/128 + y0-y) / fh
        radius2 = ((nx-.5)/.50)**2 + ((ny-.51)/.50)**2
        if touchup:
            # Filter at face scale so the effect survives preview downsampling.
            skin = cv2.inRange(ycc, (25, 115, 55), (250, 194, 164))
            mask = np.clip((1-radius2)*3, 0, 1)
            mask *= (skin > 0) & (ny > .06)
            for i in (4, 6):
                ex, ey = (face[i]-x)/fw, (face[i+1]-y)/fh
                mask[((nx-ex)/.155)**2 + ((ny-ey+.026)/.105)**2 < 1] = 0
            mx = ((face[10]+face[12])*.5-x)/fw
            my = ((face[11]+face[13])*.5-y)/fh
            mask[((nx-mx)/.24)**2 + ((ny-my)/.105)**2 < 1] = 0
            a = cv2.resize(cv2.GaussianBlur(mask, (0, 0), 1.25), (pw, ph))
            smooth = cv2.resize(cv2.bilateralFilter(sample, 13, 78, 4.5), (pw, ph))
            # Retain strong local detail such as whiskers within the skin mask.
            detail = cv2.absdiff(cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY),
                                 cv2.cvtColor(smooth, cv2.COLOR_BGR2GRAY))
            protect = np.arange(256, dtype=np.float32) / 26
            a *= cv2.LUT(detail, (.90*(touchup/100)**.8) / (1+protect**2))
            cv2.blendLinear(patch, smooth, 1-a, a, dst=patch)

        if light:
            # Smooth the meter reading, not the control. A well-lit face gets
            # mild fill, while a darker face receives more at the same setting.
            level = cv2.mean(ycc, mask=(radius2 < .50).astype(np.uint8))[0]
            target = .38 + .58 * min(1, max(0, (175-level)/115))
            self.lift = target if self.lift is None else self.lift + .10*(target-self.lift)
            tones = np.arange(256, dtype=np.float32)
            adjusted = tones + self.lift*(light/100)*tones*(1-tones/255)
            corrected = cv2.LUT(patch, np.rint(adjusted).astype(np.uint8))
            a = np.clip((2.25-radius2)/1.65, 0, 1)
            a = cv2.resize(a*a*(3-2*a), (pw, ph))
            cv2.blendLinear(patch, corrected, 1-a, a, dst=patch)
        return frame
