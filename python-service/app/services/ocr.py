from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
import pytesseract
import time


class OCRService:
    """
    Sudoku OCR service.

    Goals:
    - Correct recognition of 1-9
    - Good recognition of difficult 5/6/8
    - Avoid false empty-cell detection
    - Avoid unnecessary OCR passes
    - Keep processing time reasonable
    """

    ALLOWED_DIGITS = "123456789"

    TESSERACT_CONFIG = (
        "--psm 10 "
        "--oem 3 "
        "-c tessedit_char_whitelist=123456789"
    )
    TESSERACT_FALLBACK_CONFIG = (
        "--psm 13 --oem 3 "
        "-c tessedit_char_whitelist=123456789"
    )

    def extract_grid(
        self,
        cells: list[np.ndarray],
        rows: int,
        cols: int,
    ) -> list[list[int]]:

        start = time.perf_counter()

        values = []

        with ThreadPoolExecutor(max_workers=2) as executor:
            values = list(
                executor.map(
                    self._extract_digit,
                    cells,
                    range(len(cells)),
                )
            )

        elapsed = time.perf_counter() - start

        print(f"OCR processed {len(cells)} cells in {elapsed:.2f}s", flush=True)

        # --------------------------------------------------
        # Build grid
        # --------------------------------------------------

        grid = []

        index = 0

        for _ in range(rows):

            row = []

            for _ in range(cols):

                row.append(values[index])

                index += 1

            grid.append(row)

        return grid

    # ======================================================
    # EXTRACT DIGIT
    # ======================================================

    def _extract_digit(
        self,
        cell: np.ndarray,
        index: int,
    ) -> int:

        gray = self._to_gray(cell)

        _, ink = cv2.threshold(
            gray,
            0,
            255,
            cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU,
        )
        ink_ratio = cv2.countNonZero(ink) / ink.size

        if ink_ratio < 0.002:
            return 0

        # --------------------------------------------------
        # First OCR attempt
        # --------------------------------------------------

        processed = self._preprocess_otsu(gray)

        digit = self._ocr_string(processed)

        if digit != 0:
            # ------------------------------------------------
            # Important:
            #
            # 5 is commonly recognized incorrectly as 2/3.
            #
            # Therefore don't immediately trust 2 or 3.
            # ------------------------------------------------

            if digit not in (2, 3, 6, 8):
                return digit

        # --------------------------------------------------
        # Difficult digit
        #
        # Try adaptive threshold.
        # --------------------------------------------------

        adaptive = self._preprocess_adaptive(gray)

        digit2 = self._ocr_string(adaptive)
        if digit == 0 and digit2 == 0:
            fallback = self._ocr_string(
                processed,
                self.TESSERACT_FALLBACK_CONFIG,
            )
            if fallback:
                return fallback

        # --------------------------------------------------
        # If both methods agree, trust them.
        # --------------------------------------------------

        if (
            digit != 0
            and digit2 != 0
            and digit == digit2
        ):

            return digit

        # --------------------------------------------------
        # If one result is 5, give it priority.
        #
        # This is useful for your current image where
        # 5 is being confused with 2/3.
        # --------------------------------------------------

        if digit == 5:

            return 5

        if digit2 == 5:

            return 5

        # --------------------------------------------------
        # Third preprocessing only when necessary.
        # --------------------------------------------------

        simple = self._preprocess_simple(gray)

        digit3 = self._ocr_string(simple)

        # --------------------------------------------------
        # Voting
        # --------------------------------------------------

        candidates = [
            d
            for d in (
                digit,
                digit2,
                digit3,
            )
            if d != 0
        ]

        if not candidates:
            return 0

        # --------------------------------------------------
        # Count votes
        # --------------------------------------------------

        counts = {}

        for candidate in candidates:

            counts[candidate] = (
                counts.get(candidate, 0)
                + 1
            )

        # --------------------------------------------------
        # Most common result
        # --------------------------------------------------

        best_digit = max(
            counts,
            key=counts.get,
        )

        # --------------------------------------------------
        # Special handling:
        #
        # If OCR says 2/3/5 and 5 appears at least once,
        # prefer 5 for this difficult case.
        # --------------------------------------------------

        confusable_digits = (2, 3, 6, 8)

        if (
            5 in counts
            and any(digit in counts for digit in confusable_digits)
            and counts[5] >= max(counts.get(digit, 0) for digit in confusable_digits)
        ):
            return 5

        return best_digit

    # ======================================================
    # FAST OCR
    # ======================================================

    def _ocr_string(
        self,
        image: np.ndarray,
        config: str | None = None,
    ) -> int:

        started = time.perf_counter()
        text = pytesseract.image_to_string(
            image,
            config=config or self.TESSERACT_CONFIG,
        )

        print(f"Tesseract call took {time.perf_counter() - started:.2f}s", flush=True)

        text = text.strip()

        if not text:

            return 0

        # --------------------------------------------------
        # Keep only Sudoku digits.
        # --------------------------------------------------

        digits = [
            char
            for char in text
            if char in self.ALLOWED_DIGITS
        ]

        if len(digits) != 1:

            return 0

        return int(digits[0])

    # ======================================================
    # OTSU
    # ======================================================

    def _preprocess_otsu(
        self,
        cell: np.ndarray,
    ) -> np.ndarray:

        gray = self._prepare_gray(cell)

        _, binary = cv2.threshold(
            gray,
            0,
            255,
            cv2.THRESH_BINARY_INV
            + cv2.THRESH_OTSU,
        )

        return self._add_padding(binary)

    # ======================================================
    # ADAPTIVE
    # ======================================================

    def _preprocess_adaptive(
        self,
        cell: np.ndarray,
    ) -> np.ndarray:

        gray = self._prepare_gray(cell)

        binary = cv2.adaptiveThreshold(
            gray,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY_INV,
            31,
            7,
        )

        return self._add_padding(binary)

    # ======================================================
    # SIMPLE THRESHOLD
    # ======================================================

    def _preprocess_simple(
        self,
        cell: np.ndarray,
    ) -> np.ndarray:

        gray = self._prepare_gray(cell)

        _, binary = cv2.threshold(
            gray,
            160,
            255,
            cv2.THRESH_BINARY_INV,
        )

        return self._add_padding(binary)

    # ======================================================
    # PREPARE IMAGE
    # ======================================================

    def _prepare_gray(
        self,
        cell: np.ndarray,
    ) -> np.ndarray:

        gray = self._to_gray(cell)

        # Resize only 4x.
        # 5x was unnecessary and slower.

        gray = cv2.resize(
            gray,
            None,
            fx=4,
            fy=4,
            interpolation=cv2.INTER_CUBIC,
        )

        # Improve contrast.

        gray = cv2.normalize(
            gray,
            None,
            0,
            255,
            cv2.NORM_MINMAX,
        )

        return gray

    # ======================================================
    # PADDING
    # ======================================================

    def _add_padding(
        self,
        image: np.ndarray,
    ) -> np.ndarray:

        return cv2.copyMakeBorder(
            image,
            20,
            20,
            20,
            20,
            cv2.BORDER_CONSTANT,
            value=0,
        )

    # ======================================================
    # GRAYSCALE
    # ======================================================

    def _to_gray(
        self,
        cell: np.ndarray,
    ) -> np.ndarray:

        if cell is None:

            raise ValueError(
                "OCR received None cell"
            )

        if cell.size == 0:

            raise ValueError(
                "OCR received empty cell"
            )

        if len(cell.shape) == 3:

            return cv2.cvtColor(
                cell,
                cv2.COLOR_BGR2GRAY,
            )

        return cell.copy()