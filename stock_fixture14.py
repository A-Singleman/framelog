"""ST-029 local inventory simulator and independent acceptance vectors. No I/O or network."""
from typing import NamedTuple
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QPushButton, QWidget

BUILDS=('1.9.0','1.9.1','1.9.2')
PROJECT='ShelfPilot'
class Check(NamedTuple):
    area:str
    policy:str
    title:str
    severity:str
    sample:str
    expected:str
    control:str
    control_expected:str
    impact:str

VECTORS=(
 Check('Receive scans','Ignore repeated scan IDs within a receipt.',
       'A second scan of the same pallet increases stock','Critical',
       'P71 P71 P72','2 pallets','P71 P72 P73','3 pallets','Reconcile incoming pallet counts before putaway.'),
 Check('Reserve units','Reject quantities above on-hand stock less open holds. Enter stock, held, requested.',
       'Picker can reserve more than the free balance','Critical',
       '12 8 5','Blocked','12 8 4','Reserved 4','Competing picks could leave one shipment short. Check open holds before allocating.'),
 Check('Sellable balance','Subtract all quarantined units. Enter on hand, quarantine.',
       'Quarantined units appear available for picking','High',
       '40 7','33 available','40 0','40 available','Isolate held lots on the pick list.'),
 Check('Transfer bins','Debit the source when crediting the destination. Enter source, destination, moved.',
       'Moving units creates a phantom source balance','Critical',
       '35 12 5','30 left / 17 received balance','35 12 0','35 left / 12 received balance','Recount both bins to prevent duplicated stock.'),
 Check('Route validation','A bin cannot be its own destination. Enter source and destination codes.',
       'Self-transfers create a movement record','Medium',
       'A1 A1','Blocked','A1 B2','Routed','Exclude self-transfers from activity metrics.'),
 Check('Return inspection','Expired returns must go to quarantine. Enter shelf life remaining in days.',
       'Expired returns are routed back to sale','Critical',
       '-1','Quarantine','30','Restock','Hold expired returns in a separate bin pending inspection.'),
 Check('Lot priority','Pick the earliest expiry. Enter shelf life in days for lots A and B.',
       'Picking ignores an earlier expiry on the second lot','High',
       '42 20','Lot B','20 42','Lot A','Use manual lot selection to prevent avoidable write-offs.'),
 Check('Case unpacking','Multiply cases by pack size. Enter cartons, units per carton.',
       'Breaking cartons records cases instead of units','High',
       '3 12','36 units','3 1','3 units','Check receiving quantities in units before confirming.'),
 Check('Reorder alert','Prompt at or below the reorder point. Enter balance, threshold.',
       'Alert is skipped exactly at the reorder point','Medium',
       '6 6','Reorder','7 6','No alert','Review items at the limit to avoid shortages.'),
 Check('Cycle count','Zero is an explicit physical count. Enter book count and physical count.',
       'A zero count silently restores the prior balance','High',
       '12 0','0 counted','12 8','8 counted','Flag empty bins for manual reconciliation.'),
 Check('Adjust stock','Block a negative resulting balance. Enter balance, signed correction.',
       'Adjustment can drive inventory below zero','High',
       '5 -6','Blocked','5 -5','0 remaining','Hold corrections that exceed the book quantity.'),
 Check('Pallet planning','Round a partial pallet up to a full space. Enter units, capacity.',
       'Overflow units disappear from pallet space estimate','Medium',
       '25 12','3 spaces','24 12','2 spaces','Allow extra dock space for the last partial load.'),
 Check('Cancel reservation','Return cancelled units to the available pool. Enter free units, cancelled units.',
       'Cancelling a hold fails to release units','High',
       '4 6','10 available','4 0','4 available','Check cancelled orders when investigating unallocated stock.'),
 Check('SKU label','Keep every character of the item identifier. Enter numeric SKU.',
       'Barcode labels strip leading zeroes from SKUs','Medium',
       '00074','SKU 00074','1274','SKU 1274','Compare printed item codes with the receiving manifest.'),
 Check('Bin count label','Use the singular label for exactly one occupied bin. Enter occupied bins.',
       'Single-bin summary uses a plural label','Low',
       '1','1 bin','4','4 bins','The count remains accurate. Correct the label in the next copy update.'),
)

# Expected pass/fail is tested independently from the simulated implementation below.
EXPECTED_FAILURES=(frozenset(range(1,16)),frozenset([3,6,10,14]),frozenset([2,6,10,12]))

def preview(op,version,text):
    words=text.split()
    if op==1:
        items=words if version==0 else set(words)
        return f'{len(items)} pallets'
    if op==5:
        a,b=words
        return 'Blocked' if version>0 and a==b else 'Routed'
    if op==14:
        return 'SKU '+(str(int(words[0])) if version<2 else words[0])
    nums=tuple(map(int,words))
    a=nums[0]
    if op==6:return 'Restock' if a>=-1 else 'Quarantine'
    if op==15:return str(a)+(' bin' if version>0 and a==1 else ' bins')
    b=nums[1]
    if op==2:
        request=nums[2]
        free=a-b if version==1 else a
        return f'Reserved {request}' if request<=free else 'Blocked'
    if op==3:return f'{a-(b if version==2 else 0)} available'
    if op==4:
        q=nums[2]
        return f'{a-(q if version else 0)} left / {b+q} received balance'
    if op==7:return 'Lot B' if version>0 and b<a else 'Lot A'
    if op==8:return f'{a*b if version else a} units'
    if op==9:return 'Reorder' if a<b or version>0 and a==b else 'No alert'
    if op==10:return f'{b or a} counted'
    if op==11:return 'Blocked' if version>0 and a+b<0 else f'{a+b} remaining'
    if op==12:return f'{(a+(b-1 if version==1 else 0))//b} spaces'
    if op==13:return f'{a+(b if version else 0)} available'
    raise ValueError('Unknown operation')

class ShelfPilot(QWidget):
    """A sandboxed application. Each operation previews a change without posting it."""
    def __init__(self):
        super().__init__()
        self.setWindowTitle('ShelfPilot / Inventory sandbox')
        self.setObjectName('ShelfPilot')
        self.setFixedSize(900,520)
        self.setStyleSheet("""
        QWidget#ShelfPilot {background:#f3f6f8}
        QWidget#ShelfPilot QLabel {border:none;background:transparent;color:#152f41;font:16px "Segoe UI";padding:0}
        QWidget#ShelfPilot QLineEdit, QWidget#ShelfPilot QComboBox {font:17px "Segoe UI";padding:4px 10px;color:#153142;background:white;border:1px solid #afc1cc;border-radius:5px}
        QWidget#ShelfPilot QPushButton {color:white;background:#006455;font:600 16px "Segoe UI";border:none;border-radius:5px}
        QWidget#ShelfPilot QLabel#mast {background:#13374b}
        QWidget#ShelfPilot QLabel#brand {color:#ffffff;font:600 23px "Segoe UI"}
        QWidget#ShelfPilot QLabel#aside {color:#bce4e1;font:15px "Segoe UI"}
        QWidget#ShelfPilot QLabel#tag {color:#51697c;font:600 13px "Segoe UI"}
        QWidget#ShelfPilot QLabel#title {font:600 24px "Segoe UI"}
        QWidget#ShelfPilot QLabel#paper {background:white;border-radius:8px;border:1px solid #d7e1e8}
        QWidget#ShelfPilot QLabel#value {color:#006455;font:600 25px "Segoe UI"}
        QWidget#ShelfPilot QLabel#rule {font:15px "Segoe UI"}
        """)
        def label(name,text,x,y,width,height):
            v=QLabel(text,self)
            v.setObjectName(name)
            v.setGeometry(x,y,width,height)
            return v
        label('mast','',0,0,900,60)
        label('brand','ShelfPilot',30,9,154,38)
        label('aside','North depot    /    Inventory sandbox',195,10,339,40)
        label('aside','audit@shelfpilot.invalid',666,10,218,40)
        label('title','Stock operations',30,75,495,41)
        label('tag','BUILD',655,83,64,26)
        self.build=QComboBox(self)
        self.build.addItems(BUILDS)
        self.build.setGeometry(712,77,158,40)
        label('paper','',30,133,840,204)
        label('tag','OPERATION',55,150,380,24)
        label('tag','VALUES',480,150,350,24)
        self.op=QComboBox(self)
        self.op.setGeometry(55,178,396,46)
        self.op.addItems([f'WH-{n:02}    {v.area}' for n,v in enumerate(VECTORS,1)])
        self.entry=QLineEdit(self)
        self.entry.setGeometry(480,178,365,46)
        self.rule=label('rule','',55,229,785,33)
        self.apply=QPushButton('Preview',self)
        self.apply.setGeometry(55,272,144,42)
        label('tag','OFFLINE    /    No stock will be changed',223,277,614,32)
        label('paper','',30,355,840,133)
        label('tag','PREVIEW RESULT',55,372,470,24)
        self.result=label('value','',55,403,795,57)
        self.entry.textChanged.connect(self.result.clear)
        self.op.currentIndexChanged.connect(self.update_rule)
        self.build.currentIndexChanged.connect(self.result.clear)
        self.apply.clicked.connect(self.execute)
        self.update_rule()

    def update_rule(self):
        self.rule.setText(VECTORS[self.op.currentIndex()].policy)
        self.entry.clear()
        self.result.clear()

    def execute(self):
        try:
            result=preview(self.op.currentIndex()+1,self.build.currentIndex(),self.entry.text())
        except (IndexError,ValueError,ZeroDivisionError):
            result='Check input values'
        self.result.setText(result)
