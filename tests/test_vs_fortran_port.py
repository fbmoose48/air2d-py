"""Check vectorised model against a line-by-line port of FCOS/FSIN using the
original AIR2D polynomial Bessel functions."""
import sys, numpy as np
import os; sys.path.insert(0, os.path.dirname(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from legacy_bessel import K0, K1
from air2d.model import *

def fcos_literal(R,Z,ZD,ZL,ZB,RW,PAR1,PAR2,PAR3,QS,ATMSQ,RER=1e-6,ZMAX=100000):
    PI=np.pi; U1=PI*ZD/ZB; U2=PI*ZL/ZB; U3=PAR3/(PAR2*ZB); U4=(PI/ZB)**2; U5=PI*Z/ZB
    U6=np.sqrt(PAR1/PAR2); U7=R/U6; U8=RW/U6; F1=QS/(PI*RW); F2=2/(PI*(ZL-ZD))
    S=0.0
    for n in range(1,ZMAX):
        XBN=np.sqrt(n*n*U4+U3); V1=np.sin(n*U2)-np.sin(n*U1)
        VK0=K0(XBN*U7); VK1=K1(XBN*U8)*XBN*n
        pre=S; S+=V1*VK0*np.cos(n*U5)/VK1
        if n>1 and abs((S-pre)/S)<RER: break
    X0=np.sqrt(U3); V6=K0(X0*U7)/(K1(X0*U8)*ZB*X0)
    return 1+(F1*U6/(PAR1*ATMSQ))*(V6+F2*S)

def fsin_literal(R,Z,ZD,ZL,ZB,RW,PAR1,PAR2,QS,ATMSQ,RER=1e-6,ZMAX=100000):
    PI=np.pi; U6=np.sqrt(PAR1/PAR2); F3=2*QS/(PI*PI*(ZL-ZD)*RW); S=0.0
    for n in range(1,ZMAX):
        XM=n-0.5; XBM=XM*PI/ZB; V1=np.cos(XM*PI*ZD/ZB)-np.cos(XM*PI*ZL/ZB)
        pre=S; S+=V1*K0(XBM*R/U6)*np.sin(XM*PI*Z/ZB)/(K1(XBM*RW/U6)*XBM*XM)
        if n>1 and abs((S-pre)/S)<RER: break
    return 1+F3*U6/(PAR1*ATMSQ)*S

c=LEGACY
g=Geometry(zd=0.05,zl=1.0,zb=3.0,rw=0.083,b1=0.5,z_obs=0.1); G=g.cgs()
kr=5e-8; kz=2.5e-8; leak=1e-11; T=296.5; atm=1.0
qm=-scfm_to_mass(20.0,c)
qs=qm*air_viscosity(T,c)*c.RG*T/c.WAIR; atmsq=(atm*c.STDATM)**2
worst=0
for rft in [0.5,2,10,25,45,80]:
    a=phi(rft,0.1,g,kr,kz,leak,qm,T,atm,"hantush",c)[0]
    b_=fcos_literal(rft*FT,0.1*FT,G['zd'],G['zl'],G['zb'],G['rw'],kr,kz,leak,qs,atmsq)
    a2=phi(rft,0.5,g,kr,kz,leak,qm,T,atm,"open",c)[0]
    b2=fsin_literal(rft*FT,0.5*FT,G['zd'],G['zl'],G['zb'],G['rw'],kr,kz,qs,atmsq)
    e1=abs((1-a)-(1-b_))/abs(1-b_); e2=abs((1-a2)-(1-b2))/abs(1-b2)
    worst=max(worst,e1,e2)
    print(f"r={rft:5} ft  hantush 1-phi: vec={1-a:.6e} lit={1-b_:.6e} rel={e1:.1e} | open: vec={1-a2:.6e} lit={1-b2:.6e} rel={e2:.1e}")
print("worst relative difference in (1-phi):", worst)
