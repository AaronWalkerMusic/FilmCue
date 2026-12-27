"""Accessible native controls with explicit contrast on the dark workspace."""
from PySide6.QtWidgets import QCheckBox,QStyleOptionButton,QStyle
from PySide6.QtGui import QPainter,QColor,QPen
from PySide6.QtCore import Qt,QRectF,QPointF

class VisibleCheckBox(QCheckBox):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.setMinimumHeight(30)
        self.setStyleSheet('QCheckBox{spacing:9px;} QCheckBox::indicator{width:24px;height:24px;}')

    def paintEvent(self,event):
        super().paintEvent(event)
        option=QStyleOptionButton();self.initStyleOption(option)
        rect=QRectF(self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator,option,self)).adjusted(1,1,-1,-1)
        painter=QPainter(self);painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor('#f2f7fc' if self.isEnabled() else '#8a9eaf'),2))
        painter.setBrush(QColor('#6bdfc6' if self.isChecked() else '#344f69'))
        painter.drawRoundedRect(rect,3,3)
        if self.isChecked():
            painter.setPen(QPen(QColor('#102a2b'),3,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
            painter.drawLine(QPointF(rect.left()+5,rect.center().y()),QPointF(rect.left()+9,rect.bottom()-5))
            painter.drawLine(QPointF(rect.left()+9,rect.bottom()-5),QPointF(rect.right()-4,rect.top()+5))
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush);painter.setPen(QPen(QColor('#6bdfc6'),1,Qt.PenStyle.DotLine));painter.drawRect(rect.adjusted(-1,-1,1,1))
        painter.end()
