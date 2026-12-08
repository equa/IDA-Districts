#background calculation of the pipe statics (change statics-steel-solver): a QgsTask with progress and cancel on a
#connection of its own; it never touches widgets, the report opens in finished() in the main thread
import traceback

import psycopg2.extras
from qgis.core import QgsTask
from qgis.PyQt.QtCore import pyqtSignal

from . import statics_solve_db as ssd


class StaticsTask(QgsTask):
    """Calculates the version on conn (opened in the main thread, used only here) and writes the results.
    on_done(ok, payload): payload is the result dict, or the refusal / error text, or None when cancelled."""

    #(step, detail): emitted in the task's thread, delivered queued to the progress dialog in the main thread
    stageChanged = pyqtSignal(str, str)

    def __init__(self, description, conn, schema, on_done, periods=None):
        #the default flags include cancel (no enum access, same on QGIS 3.44 and 4.2)
        super().__init__(description)
        #periods: versions/<version>/periods.json, read in the main thread (the week weights of a period run)
        self.conn, self.schema, self.on_done, self.periods = conn, schema, on_done, periods
        self.result, self.error, self.refused = None, None, None

    def run(self):
        from .translations import tr_msg
        cur = self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        try:
            result = ssd.calculate(cur, self.schema, progress=self.setProgress, cancelled=self.isCanceled, periods=self.periods,
                                   stage=lambda step, detail='': self.stageChanged.emit(step, detail or ''))
            if result is None or self.isCanceled():
                return False
            self.stageChanged.emit(tr_msg('Writing the results'), '')
            self.setProgress(ssd.PROGRESS_WRITE)
            ssd.writeResults(cur, self.schema, result)
            self.setProgress(100.0)
            self.result = result
            return True
        except ssd.Refused as e:
            self.refused = str(e)
            return False
        except Exception:
            self.error = traceback.format_exc()
            return False

    def finished(self, ok):
        try:
            self.conn.close()
        except Exception:
            pass
        if ok:
            self.on_done(True, self.result)
        elif self.refused is not None:
            self.on_done(False, ('refused', self.refused))
        elif self.error is not None:
            self.on_done(False, ('error', self.error))
        else:
            self.on_done(False, None)
