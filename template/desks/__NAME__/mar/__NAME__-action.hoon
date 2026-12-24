::  Turns {"add": "text"} or {"del": "text"} from the page into an action.
/-  *__NAME__
|_  act=action
++  grab
  |%
  ++  noun  action
  ++  json
    |=  jon=^json
    ^-  action
    %.  jon
    %-  of:dejs:format
    :~  [%add so:dejs:format]
        [%del so:dejs:format]
    ==
  --
++  grow
  |%
  ++  noun  act
  --
++  grad  %noun
--
