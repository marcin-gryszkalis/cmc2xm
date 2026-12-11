{ CMC 2 XM converter (c)1997 Marcin Gryszkalis }
{ dagoon@polbox.com  or Dagoon on #Trax }
{ $A-,B-,D+,E-,F-,G+,I-,L-,N-,O-,P-,Q-,R-,S-,T-,V-,X+,Y-}
{$M 16384,0,64000}
Program xm2midi;
{Uses IncMisc,IncBin,Crt,IncDisk;}
Uses Crt, dos;

Type DWord=Array[0..1] of Word;

Type XMHeader=Record
IDtxt:Array[0..16] of Char;
Title:Array[0..19] of Char;
xx1a:Char;                                                         {always $1a}
Track:Array[0..19] of Char;
VerNo:word;
HdrSize:DWord;
SngLen:word;
RePos:word;
ChnNo:word;
PatNo:word;
InsNo:word;
FrqTab:word;
Tempo:word;
BPM:word;
PatTab:Array[0..$ff] of Byte;
End;

Type XMPattern=Record
PatHdrLen:dword;
PackType:Byte;
RowNo:word;
Size:word;                                                          { PACKED! }
End;

Type CMCTrack=Array[0..84] of Byte;

Type CMCHeader=Record
EXEHdrFFFF:word;
EXEStart:word;
EXEEnd:word;
IdTxt:Array[0..18] of Byte;
Tempo:Byte;
PatternAddrLSB:Array[0..63] of Byte;
PatternAddrMSB:Array[0..63] of Byte;
{InstrDef:array[0..] of byte;
SoundIntDef:array[0..$200-$130] of byte;}
{Tracks:array[0..2] of CMCTrack;}
End;

CMCPattern=Array[0..63,0..1] of Byte;

Var
XMH:XMHeader;
XMP:XMPattern;
CMCH:CMCHeader;
CMCP:CMCPattern;
CP:Array[0..63] of CMCPattern;
InsNow,PosNow:Byte;
PA:word;                                                            {patt addr}
CT:Array[0..2] of CMCTrack;
TrackCtrl:Array[$80..$ff] of String[2];
sf,df:File;
sft,dft:String;
i,j,k:word;
a:Byte;
b,b1:Integer;
v:word;
fp1,fp2:longint;

s:String;

Function FileExist( F:String ):Boolean;
Var
X: SearchRec;
Begin
   FindFirst(F, AnyFile, X);
   FileExist:= DosError = 0;
End;                                                            { FileExists }

Procedure CWriteln(s:string);
var i:integer;
begin
For i:=1 to Round((80-length(s))/2) do write(' ');
Writeln(s);
end;

Procedure FE(ss:String);
Begin
   WriteLn('*** FATAL ERROR!');
   WriteLn('*** ',ss);
   Close(sf);Close(df);
   Halt(255);
End;

Procedure l1;                                                       {draw line}
Var i:Byte;
Begin
   For i:=1 to 79 do Write('Ä');
   WriteLn;
End;


Procedure Inskipp(Var f:File;i:longint);
{skip bytes in file, Stainless-steel Rat rulez}
Var j:longint;
Begin
   j:=FilePos(f);
   Seek(f,j+i);
End;

Function IOErrorText(a:integer):string;
var s:string;
begin
case a of
  0 :s:='No error';
  1 :s:='Invalid function number';
  2 :s:='File not found';
  3 :s:='Path not found';
  4 :s:='Too many open files';
  5 :s:='File access denied';
  6 :s:='Invalid file handle';
 12 :s:='Invalid file access code';
 15 :s:='Invalid drive number';
 16 :s:='Cannot remove current directory';
 17 :s:='Cannot rename across drives';
 18 :s:='No more files';
100 :s:='Disk read error';
101 :s:='Disk write error';
102 :s:='File not assigned';
103 :s:='File not open';
104 :s:='File not open for input';
105 :s:='File not open for output';
106 :s:='Invalid numeric format';
150 :s:='Disk is write-protected';
151 :s:='Bad drive request struct length';
152 :s:='Drive not ready';
154 :s:='CRC error in data';
156 :s:='Disk seek error';
157 :s:='Unknown media type';
158 :s:='Sector Not Found';
159 :s:='Printer out of paper';
160 :s:='Device write fault';
161 :s:='Device read fault';
162 :s:='Hardware failure';
200 :s:='Division by zero';
201 :s:='Range check error';
202 :s:='Stack overflow error';
203 :s:='Heap overflow error';
204 :s:='Invalid pointer operation';
205 :s:='Floating point overflow';
206 :s:='Floating point underflow';
207 :s:='Invalid floating point operation';
208 :s:='Overlay manager not installed';
209 :s:='Overlay file read error';
210 :s:='Object not initialized';
211 :s:='Call to abstract method';
212 :s:='Stream registration error';
213 :s:='Collection index out of range';
214 :s:='Collection overflow error';
215 :s:='Arithmetic overflow error';
216 :s:='General Protection fault';
end;
IOErrorText:=s;
end;


procedure iocheck;
var io:integer;
begin
io:=IOResult;if io>0 then
begin
l1;
FE(IOErrorText(io));
end;
end;

Function Hex(Num : longint; Places : byte) : string;
const HexTab : array[0..15] of Char = '0123456789ABCDEF';
var
  HS : string[8];
  Digit : byte;
Begin
  HS[0] := Chr(Places);
  for Digit := Places downto 1 do
  begin
    HS[Digit] := HexTab[Num and $0000000F];
    Num := Num shr 4
  end;
  Hex := HS;
End; { Hex }

Function ToUpper(S : string) : string; assembler;
Asm
  PUSH DS
  CLD
  LDS SI,S
  LES DI,@Result
  LODSB
  STOSB
  XOR AH,AH
  XCHG AX,CX
  JCXZ @@3
@@1:
  LODSB
  CMP AL,'a'
  JB  @@2
  CMP AL,'z'
  JA  @@2
  SUB AL,20h
@@2:
  STOSB
  LOOP @@1
@@3:
  POP DS
End; { ToUpper }

Procedure ClearKeyBuf;
var m:char;
begin
  while keypressed do
  m:=readkey;
end;

Procedure wfk;
begin
     repeat until keypressed;
      ClearKeyBuf;
end;


{ --- main --- }


Begin
   TrackCtrl[$8f]:='S:';                                    {Stop (sound fade)}
   TrackCtrl[$9f]:='J:';                         {Jump (position in 2nd track)}
   TrackCtrl[$af]:='U:';                   {Up (jump up, value from 2nd track)}
   TrackCtrl[$bf]:='D:';               {Down (jump down, value from 2nd track)}
   TrackCtrl[$cf]:='T:';                       {Set Tempo (value in 2nd track)}
   TrackCtrl[$df]:='R:';{Replay (loop n times on m lines, n in 3rd track, m in 2nd track)}
   TrackCtrl[$ef]:='B:';{Break (stop, jump up to another break or to 1st line)}
   TrackCtrl[$fe]:='--';
   TrackCtrl[$ff]:='--';


   l1;
   CWriteln('CMC2XM converter ver 1.0.4 by Marcin Gryszkalis, (c) 1997, freeware');
   CWriteln('contact: dagoon@polbox.com or Dagoon on #Trax');
   l1;

   If ParamCount=0 then FE('No filename.ext specified.') Else sft:=ParamStr(1);
{   sft:='d:\xm2mid\fred.cmc';}
   If not FileExist(sft) then FE('File not found.');

   If Pos('\',sft)>0 then s:=Copy(sft,Pos('\',sft)+1,12) Else s:=sft;
   s:='CMC2XM:'+s;
   Repeat s:=s+' ' until Length(s)=20;
   For i:=0 to 18 do XMH.Title[i]:=s[i+1];
   { ??? lost ??? XMH.Title[19] }

   Assign(sf,sft);
   FileMode:=0;
   Reset(sf,1);
   iocheck;
   BlockRead(sf,CMCH,6+19+64*2);                                            {?}
   iocheck;
   WriteLn('File:            ',sft);
   Write('ID text:         ');
   For i:=0 to 18 do Write(Chr(CMCH.IdTxt[i]-128)); WriteLn;
   WriteLn('Tempo:           ',CMCH.Tempo);
   WriteLn('CMC start addr:  $',Hex(CMCH.EXEStart,4));
   WriteLn('CMC end addr:    $',Hex(CMCH.EXEEnd,4));
   l1;
   wfk;
   WriteLn('Pattern Addr Table:');
   For i:=0 to 63 do
   Begin
      Write('$',Hex(CMCH.PatternAddrMSB[i],2),Hex(CMCH.PatternAddrLSB[i],2),'   ');
   End;
   WriteLn;

   For i:=0 to 63 do
   Begin
      InsNow:=0;
      PosNow:=0;
      PA:=((CMCH.PatternAddrMSB[i])*256)+CMCH.PatternAddrLSB[i];
      If (PA>$600) and (PA<$EFFF) then
      Begin
         Seek(sf,PA-CMCH.EXEStart+6);
         iocheck;
         Repeat
            BlockRead(sf,a,1);
            iocheck;
            If a<$ff then
            Begin
               If a<$1a then InsNow:=a;
               If (a>$3f) and (a<$7f) then
               Begin
                  CP[i][PosNow,0]:=a-$3f;
                  CP[i][PosNow,1]:=InsNow;
                  Inc(PosNow);
               End;
               If (a>$7f) then
               Begin
                  Inc(PosNow,a-$7f);
               End;
            End;
         Until (a=$ff);
      End;
   End;
   l1;
   wfk;

   Seek(sf,$206);
   iocheck;
   BlockRead(sf,CT,$100);
   iocheck;
   WriteLn('Track data:');
   For i:=0 to 13 do
   Begin
{      Write(' ');}
      For j:=0 to 5 do
      Begin
         Write(Hex(i+j*14,2),':');
         If CT[0,i+j*14]>64 then Write(TrackCtrl[CT[0,i+j*14]]) Else Write(Hex(CT[0,i+j*14],2));
         Write(' ');
         If CT[1,i+j*14]>64 then Write(TrackCtrl[CT[1,i+j*14]]) Else Write(Hex(CT[1,i+j*14],2));
         Write(' ');
         If CT[2,i+j*14]>64 then Write(TrackCtrl[CT[2,i+j*14]]) Else Write(Hex(CT[2,i+j*14],2));
         Write('  ');
      End;
      WriteLn;
   End;

   XMH.SngLen:=0;
   For i:=0 to $53 do
   If ((CT[0,i]<>$ff) and (CT[0,i]<>$fe)) or
   ((CT[1,i]<>$ff) and (CT[1,i]<>$fe)) or
   ((CT[2,i]<>$ff) and (CT[2,i]<>$fe)) then Inc(XMH.SngLen);
   l1;
   wfk;

   (*
      For i:=0 to 63 do                                                    {patts}
         Begin
            For j:=0 to 63 do                                                  {rows}
            Begin
               WriteLn( Hex(i,2) ,' ', Hex(j,2) ,' ', Hex(CP[i][j,0],2) ,' ', Hex(CP[i][j,1],2) );
End;
wfk;
End;
*)


Close(sf);
iocheck;

XMH.IDTxt:='Extended Module: ';
XMH.Title:=XMH.Title;
XMH.xx1a:=Chr($1a);
XMH.Track:='CMC2XM ver 1.0.4    ';
XMH.VerNo:=$0104;
XMH.HdrSize[0]:=276;
XMH.HdrSize[1]:=0;
{XMH.SngLen:=;} {count}
XMH.RePos:=0;
XMH.ChnNo:=4;
XMH.PatNo:=XMH.SngLen;                                                      {c}
XMH.InsNo:=0;
XMH.FrqTab:=1;
XMH.Tempo:=CMCH.Tempo;
XMH.BPM:=125;
For i:=0 to XMH.SngLen-1 do
XMH.PatTab[i]:=i;                                                           {c}
s:=Copy(sft,1,Pos('.',sft)-1)+'.XM';
WriteLn('Writing ',ToUpper(s));
Assign(df,s);
ReWrite(df,1);
iocheck;

BlockWrite(df,XMH,336);
iocheck;

XMP.PatHdrLen[0]:=9;
XMP.PackType:=0;
XMP.RowNo:=64;
XMP.Size:=0;                                                               {c!}

For i:=0 to XMH.SngLen-1 do
Begin
   BlockWrite(df,XMP,9);
   iocheck;

   fp1:=FilePos(df);
   v:=0;
   For j:=0 to 63 do
   For k:=0 to 3 do
   Begin
      a:=0;
      b:=CT[k][i];
      b1:=CT[0][i];
      If (b1>$80) or                                             {skip R: etc.}
      (b>$80) or
      ( (b<$fe) and (CP[b][j,0]=0) ) or
      (k=3) then
      Begin
         a:=$80;
         BlockWrite(df,a,1);
         iocheck;
         inc(v);
      End
      Else
      Begin
         a:=130; {b10000011;}
         BlockWrite(df,a,1);
         iocheck;
         a:=CP[b][j,0]+12+12;                                          {transp}
         BlockWrite(df,a,1);
         iocheck;
         a:=CP[b][j,1]+1;                              {cmc 0..25, xm 1..$ff? }
         BlockWrite(df,a,1);
         iocheck;
         inc(v,3);
      End;
   End;
   fp2:=FilePos(df);
   Seek(df,fp1-2);
   iocheck;
   a:=Lo(v);
   BlockWrite(df,a,1);
   iocheck;
   a:=Hi(v);
   BlockWrite(df,a,1);
   iocheck;
   Seek(df,fp2);
End;
Close(df);
iocheck;

End.
