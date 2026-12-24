::  %__NAME__: one list, one action, one page at /apps/__NAME__.
::
/-  *__NAME__
/+  default-agent, dbug, server
/*  page  %html  /app/__NAME__/index/html
|%
::  Saved state. Never edit a version that has run on a ship you care about:
::  add state-1 beside it and convert in +on-load.
::
+$  versioned-state  $%(state-0)
+$  state-0  [%0 entries=(list entry)]
+$  card  card:agent:gall
++  to-json
  |=  entries=(list entry)
  ^-  json
  [%a (turn entries |=(=entry `json`[%s entry]))]
--
%-  agent:dbug
=|  state-0
=*  state  -
^-  agent:gall
|_  =bowl:gall
+*  this  .
    def   ~(. (default-agent this %|) bowl)
++  on-init
  ^-  (quip card _this)
  :_  this
  [%pass /eyre/connect %arvo %e %connect [~ /apps/__NAME__] dap.bowl]~
++  on-save  !>(state)
++  on-load
  |=  =vase
  ^-  (quip card _this)
  =/  old  !<(versioned-state vase)
  ?-  -.old
    %0  `this(state old)
  ==
++  on-poke
  |=  [=mark =vase]
  ^-  (quip card _this)
  ?+    mark  (on-poke:def mark vase)
      %__NAME__-action
    ::  Private by default: only this ship may change the list.
    ?>  =(src our):bowl
    =/  act  !<(action vase)
    =.  entries
      ?-  -.act
        %add  [entry.act (skip entries |=(=entry =(entry entry.act)))]
        %del  (skip entries |=(=entry =(entry entry.act)))
      ==
    :_  this
    [%give %fact ~[/entries] %json !>((to-json entries))]~
  ::
      %handle-http-request
    =+  !<([id=@ta req=inbound-request:eyre] vase)
    :_  this
    %+  give-simple-payload:app:server  id
    %+  require-authorization-simple:app:server  req
    ?.  =(%'GET' method.request.req)  [[405 ~] ~]
    (html-response:gen:server (as-octs:mimes:html page))
  ==
++  on-watch
  |=  =path
  ^-  (quip card _this)
  ?+    path  (on-watch:def path)
      [%http-response *]  `this
      [%entries ~]
    ?>  =(src our):bowl
    :_  this
    [%give %fact ~ %json !>((to-json entries))]~
  ==
++  on-peek
  |=  =path
  ^-  (unit (unit cage))
  ?+  path  (on-peek:def path)
    [%x %entries ~]  ``json+!>((to-json entries))
  ==
++  on-arvo
  |=  [=wire =sign-arvo]
  ^-  (quip card _this)
  ?.  ?=([%eyre %bound *] sign-arvo)  (on-arvo:def wire sign-arvo)
  ~?  !accepted.sign-arvo  [dap.bowl %could-not-bind binding.sign-arvo]
  `this
++  on-agent  on-agent:def
++  on-leave  on-leave:def
++  on-fail   on-fail:def
--
